import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Options } from "../../lib/api";
import { OriginalsSection } from "../admin/OriginalsSection";
import { Reexamine } from "./Reexamine";
import { RetentionNote } from "./RetentionNote";

type Answer = { status?: number; body?: unknown };
const OPTIONS: Options = {
  dkim_lookup: false,
  dns_servers: [], 
  original_days: 7,
  require_second_step: false,
};

/** Answers by method and path, and remembers what was sent. */
function serve(answers: Record<string, Answer | ((body: string) => Answer)>) {
  const sent: string[] = [];
  vi.stubGlobal("fetch", (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/api/v1", "")}`;
    const text = typeof init.body === "string" ? init.body : "";
    sent.push(text ? `${key} ${text}` : key);
    const found = answers[key];
    if (!found) throw new Error(`unexpected request: ${key}`);
    const { status = 200, body } = typeof found === "function" ? found(text) : found;
    return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
  });
  return sent;
}

function Address() {
  return <output>{useLocation().pathname}</output>;
}

function show(children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/analyses/a"]}>
        {children}
        <Address />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const kept = { kept_until: "2026-12-30T10:00:00Z", can_delete: true, can_open_attached: false };

vi.stubGlobal("scrollTo", () => undefined);
afterEach(() => vi.restoreAllMocks());

test("nothing is shown when no original is kept", async () => {
  const sent = serve({
    "GET /analyses/a/original": { body: { ...kept, kept_until: null, can_delete: false } },
  });
  show(<Reexamine analysisId="a" />);
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.queryByText(/kept/)).toBeNull();
});

test("examining again opens the new analysis", async () => {
  const sent = serve({
    "GET /analyses/a/original": { body: kept },
    "POST /analyses/a/examinations": { status: 202, body: { job_id: "j", analysis_id: null } },
    "GET /jobs/j": { body: { status: "done", analysis_id: "b" } },
  });
  show(<Reexamine analysisId="a" />);
  await userEvent.click(await screen.findByRole("button", { name: "Examine again" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe("/analyses/b"));
  expect(sent).toContain('POST /analyses/a/examinations {"embedded_index":null}');
});

test("a refusal is shown and the state is read again", async () => {
  let gone = false;
  serve({
    "GET /analyses/a/original": () => ({ body: gone ? { ...kept, kept_until: null } : kept }),
    "DELETE /analyses/a/original": () => {
      gone = true;
      return { status: 404, body: { message: "The original email is not kept." } };
    },
  });
  show(<Reexamine analysisId="a" />);
  await userEvent.click(await screen.findByRole("button", { name: "Delete the original" }));
  await userEvent.click(screen.getByRole("button", { name: "Delete the original" }));
  expect((await screen.findByRole("alert")).textContent).toBe("The original email is not kept.");
  await waitFor(() => expect(screen.queryByRole("button")).toBeNull());
});

test("only people who may delete the original see the button", async () => {
  serve({ "GET /analyses/a/original": { body: { ...kept, can_delete: false } } });
  show(<Reexamine analysisId="a" />);
  await screen.findByRole("button", { name: "Examine again" });
  expect(screen.queryByRole("button", { name: "Delete the original" })).toBeNull();
});

test("the note about uploads follows the setting and admits what it does not know", async () => {
  serve({ "GET /retention": { body: { original_days: 0 } } });
  const off = show(<RetentionNote />);
  expect(off.container.textContent).toContain("Checking what happens");
  await screen.findByText(/The email is deleted after the analysis/);
  off.unmount();
  serve({ "GET /retention": { body: { original_days: 1 } } });
  const on = show(<RetentionNote />);
  await screen.findByText(/is kept for up to 1 day\./);
  expect(on.container.textContent).not.toContain("deleted after the analysis");
  on.unmount();
  serve({ "GET /retention": { status: 500, body: {} } });
  show(<RetentionNote />);
  await screen.findByText(/Could not check/);
});

test("lowering the number asks first, raising it does not", async () => {
  const sent = serve({
    "GET /settings": { body: OPTIONS },
    "PUT /settings": (body) => ({ body: JSON.parse(body) as unknown }),
  });
  show(<OriginalsSection options={OPTIONS} />);
  const field = screen.getByLabelText("Days to keep an email");
  const saves = () => sent.filter((s) => s.startsWith("PUT")).length;

  await userEvent.clear(field);
  await userEvent.type(field, "3{Enter}");
  // Enter again must not confirm.
  await userEvent.type(field, "{Enter}");
  expect(screen.getByText(/older than 3 days will be deleted now/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Do not change it" }));
  expect((field as HTMLInputElement).value).toBe("7");
  expect(saves()).toBe(0);

  await userEvent.clear(field);
  await userEvent.type(field, "30{Enter}");
  await screen.findByText("Saved. New emails are kept for 30 days.");
  expect(saves()).toBe(1);

  await userEvent.clear(field);
  await userEvent.type(field, "0{Enter}");
  expect(screen.getByText(/All kept emails will be deleted now/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Delete them and save" }));
  await screen.findByText("Saved. No email is kept.");
  expect(sent.at(-1)).toContain('"original_days":0');
});
