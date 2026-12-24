import { expect, test } from "vitest";
import { menuOf, placeOf } from "./pages";

const names = (role: Parameters<typeof menuOf>[0]) => menuOf(role).flatMap((g) => g.pages.map((p) => p.label));

test("every role sees only its own pages", () => {
  expect(names("viewer")).toEqual(["Cases", "Analyses", "Rules", "Detection quality"]);
  expect(names("analyst")).toEqual([
    "Dashboard", "Cases", "History", "Disagreements", "Indicators", "Trusted domains",
    "Rules", "Detection quality",
  ]);
  expect(names("administrator")).toEqual([...names("analyst"), "Users", "Audit log", "Settings"]);
});

test("a page inside a list names that list", () => {
  expect(placeOf("/analyses/7", "analyst")).toEqual({ name: "Result", parent: { to: "/history", name: "History" } });
  expect(placeOf("/analyses/7", "viewer").parent?.name).toBe("Analyses");
  expect(placeOf("/cases/7", "viewer").parent?.to).toBe("/cases");
  expect(placeOf("/batches/7", "analyst").name).toBe("Batch");
});

test("a page that a role cannot open is not named", () => {
  for (const path of ["/users", "/settings", "/audit"]) {
    expect(placeOf(path, "analyst").name).toBe("Page not found");
  }
  expect(placeOf("/dashboard", "viewer").name).toBe("Page not found");
  expect(placeOf("/batches/7", "viewer").name).toBe("Page not found");
  expect(placeOf("/nothing", "administrator").name).toBe("Page not found");
});

test("the start page and the menu use the same names as the browser tab", () => {
  expect(placeOf("/", "analyst").name).toBe("Examine an email");
  for (const page of menuOf("administrator").flatMap((g) => g.pages)) {
    expect(placeOf(page.to, "administrator")).toEqual({ name: page.label });
  }
});
