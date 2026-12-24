import { isUnattended } from "./activity";
import type { components } from "./api-types";

type Schemas = components["schemas"];
export type AnalysisResult = Schemas["AnalysisResult"];
export type SavedAnalysis = Schemas["SavedAnalysis"];
export type AnalysisItem = Schemas["AnalysisItem"];
export type Options = Schemas["Options"];
export type AuthStatus = Schemas["AuthStatus"];
export type Finding = Schemas["Finding"];
export type InputType = Schemas["InputType"];
export type Severity = Schemas["Severity"];
export type RiskClass = Schemas["RiskClass"];
export type Place = Schemas["Place"];
export type Me = Schemas["Me"];
export type Role = Schemas["Role"];
export type User = Schemas["UserOut"];
export type AuditEvent = Schemas["AuditOut"];
export type Case = Schemas["CaseOut"];
export type CaseItem = Schemas["CaseItem"];
export type CaseEvent = Schemas["CaseEventOut"];
export type CaseStatus = Schemas["CaseStatus"];
export type CaseChange = Schemas["CaseChange"];
export type Person = Schemas["PersonOut"];
export type PersonWithRole = Schemas["PersonWithRole"];
export type Verdict = Schemas["VerdictOut"];
export type VerdictKind = Schemas["VerdictKind"];
export type DisagreementReport = Schemas["DisagreementReport"];

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code = "",
  ) {
    super(message);
  }
}

// Kept in memory only. After a reload it comes back with /auth/me.
let csrfToken = "";

export async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.method && init.method !== "GET") headers.set("X-CSRF-Token", csrfToken);
  else if (isUnattended()) headers.set("X-Unattended", "1");
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { ...init, headers });
  } catch {
    throw new ApiError("The PhishGuard server did not answer. Check that it is running.", 0);
  }
  if (!response.ok) throw await problem(response);
  return response;
}

export function send(method: string, path: string, body?: unknown): Promise<Response> {
  return request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

async function problem(response: Response): Promise<ApiError> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "message" in body && typeof body.message === "string") {
      const code = "code" in body && typeof body.code === "string" ? body.code : "";
      return new ApiError(body.message, response.status, code);
    }
  } catch {
    // Not JSON: a proxy answered instead of the API.
  }
  return new ApiError(`The server answered with an error (${response.status}).`, response.status);
}

function remember(me: Me): Me {
  csrfToken = me.csrf_token;
  return me;
}

/** The signed-in user, or null. */
export async function fetchMe(): Promise<Me | null> {
  try {
    return remember((await (await request("/auth/me")).json()) as Me);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

/** The signed-in user, or null when a code is needed too. */
export async function login(body: Schemas["LoginBody"]): Promise<Me | null> {
  return signedIn(await send("POST", "/auth/login", body));
}

export async function loginWithCode(code: string): Promise<Me | null> {
  return signedIn(await send("POST", "/auth/login/code", { code }));
}

async function signedIn(response: Response): Promise<Me | null> {
  const { me } = (await response.json()) as Schemas["LoginResult"];
  if (!me) return null;
  // Some browsers silently refuse the cookie. Without this check, only the empty form would come back.
  const kept = await fetchMe();
  if (!kept) {
    throw new ApiError(
      "Your sign-in was accepted, but this browser did not keep it. Allow cookies for this address, or use an up-to-date browser.",
      0,
    );
  }
  return kept;
}

export async function logout(): Promise<void> {
  try {
    await send("POST", "/auth/logout");
  } catch (error) {
    // The session had already ended, which is what was asked for.
    if (!(error instanceof ApiError && error.status === 401)) throw error;
  }
  csrfToken = "";
}

export async function choosePassword(body: Schemas["PasswordBody"]): Promise<void> {
  await send("POST", "/auth/password-reset", body);
}

export interface AnalysisRequest {
  name: string;
  data: Blob;
  inputType: InputType;
  embeddedIndex?: number;
}

/** Hand the email to the worker and wait. Returns the ID of the saved analysis. */
export async function analyze(input: AnalysisRequest, here: AbortSignal): Promise<Examined> {
  const query = new URLSearchParams({ input_type: input.inputType });
  if (input.embeddedIndex !== undefined) query.set("embedded_index", String(input.embeddedIndex));
  const response = await request(`/analyses?${query}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/octet-stream",
      // toWellFormed: a file name may hold half a character, which cannot be encoded.
      "X-File-Name": encodeURIComponent(input.name.slice(0, 200).toWellFormed()),
    },
    body: input.data,
  });
  return waitForResult((await response.json()) as Schemas["Submission"], here);
}

export interface Examined {
  /** The ID of the saved analysis. */
  id: string;
  /** False when the same file was examined before. */
  isNew: boolean;
}

/**
 * Follow a submitted email until it is analyzed.
 * Stops asking when the person leaves. The analysis itself goes on, and the history shows it.
 */
export async function waitForResult(
  submission: Schemas["Submission"],
  here: AbortSignal,
): Promise<Examined> {
  here.throwIfAborted();
  if (submission.analysis_id) return { id: submission.analysis_id, isNew: false };
  for (;;) {
    const job = (await (await request(`/jobs/${submission.job_id}`)).json()) as Schemas["JobOut"];
    here.throwIfAborted();
    if (job.status === "done") {
      if (job.analysis_id) return { id: job.analysis_id, isNew: true };
      throw new ApiError("The analysis was deleted before it could be shown.", 404);
    }
    if (job.status === "failed") {
      throw new ApiError(job.error_message ?? "The email could not be analyzed.", 422);
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
    here.throwIfAborted();
  }
}

export async function fetchAnalysis(id: string): Promise<SavedAnalysis> {
  return (await (await request(`/analyses/${encodeURIComponent(id)}`)).json()) as SavedAnalysis;
}

export async function deleteAnalysis(id: string): Promise<void> {
  await request(`/analyses/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function fetchHistory(query: string, signal?: AbortSignal): Promise<Schemas["AnalysisPage"]> {
  return (await (await request(`/analyses?${query}`, { signal })).json()) as Schemas["AnalysisPage"];
}

export async function fetchCases(query: string, signal?: AbortSignal): Promise<Schemas["CasePage"]> {
  return (await (await request(`/cases?${query}`, { signal })).json()) as Schemas["CasePage"];
}

export async function fetchCase(id: string): Promise<Case> {
  return (await (await request(`/cases/${encodeURIComponent(id)}`)).json()) as Case;
}

/** Returns the ID of the new case. */
export async function createCase(title: string, analysisIds: string[]): Promise<string> {
  const response = await send("POST", "/cases", { title, analysis_ids: analysisIds });
  return ((await response.json()) as Schemas["CreatedCase"]).id;
}

export async function changeCase(id: string, change: CaseChange): Promise<void> {
  await send("PATCH", `/cases/${id}`, change);
}

export async function addNote(caseId: string, text: string): Promise<void> {
  await send("POST", `/cases/${caseId}/notes`, { text });
}

export async function addToCase(caseId: string, analysisId: string): Promise<void> {
  await send("PUT", `/cases/${caseId}/analyses/${analysisId}`);
}

export async function removeFromCase(caseId: string, analysisId: string): Promise<void> {
  await send("DELETE", `/cases/${caseId}/analyses/${analysisId}`);
}

export async function share(what: "cases" | "analyses", id: string, userId: string): Promise<void> {
  await send("POST", `/${what}/${id}/shares`, { user_id: userId });
}

export async function unshare(what: "cases" | "analyses", id: string, userId: string): Promise<void> {
  await send("DELETE", `/${what}/${id}/shares/${userId}`);
}

export async function addVerdict(id: string, body: Schemas["NewVerdict"]): Promise<void> {
  await send("POST", `/analyses/${id}/verdicts`, body);
}

export async function fetchPeople(): Promise<PersonWithRole[]> {
  return (await (await request("/people")).json()) as PersonWithRole[];
}

export async function fetchDisagreements(query: string): Promise<DisagreementReport> {
  return (await (await request(`/disagreements?${query}`)).json()) as DisagreementReport;
}

export const exportUrl = (query: string) => `/api/v1/exports/analyses?${query}`;

export async function fetchUsers(offset: number, limit: number): Promise<Schemas["UserPage"]> {
  return (await (await request(`/users?offset=${offset}&limit=${limit}`)).json()) as Schemas["UserPage"];
}

export async function createUser(body: Schemas["NewUser"]): Promise<Schemas["CreatedUser"]> {
  return (await (await send("POST", "/users", body)).json()) as Schemas["CreatedUser"];
}

export async function changeUser(id: string, body: Schemas["UserChange"]): Promise<User> {
  return (await (await send("PATCH", `/users/${id}`, body)).json()) as User;
}

export async function createPasswordLink(id: string): Promise<Schemas["PasswordLink"]> {
  return (await (await send("POST", `/users/${id}/password-link`)).json()) as Schemas["PasswordLink"];
}

export async function removeSecondStep(id: string): Promise<void> {
  await send("DELETE", `/users/${id}/second-step`);
}

export async function fetchOptions(): Promise<Options> {
  return (await (await request("/settings")).json()) as Options;
}

export async function changeOptions(body: Options): Promise<Options> {
  return (await (await send("PUT", "/settings", body)).json()) as Options;
}

export async function fetchAudit(before: number | null): Promise<Schemas["AuditPage"]> {
  const query = before === null ? "" : `?before=${before}`;
  return (await (await request(`/audit${query}`)).json()) as Schemas["AuditPage"];
}
