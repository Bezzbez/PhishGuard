import { expect, test } from "vitest";
import type { CaseEvent } from "../../lib/api";
import { caseQuery, eventText, moveLabel } from "./cases";

const event = (change: Partial<CaseEvent>): CaseEvent => ({
  id: 1,
  at: "2026-12-23T10:00:00Z",
  actor: "Ann",
  action: "created",
  person: null,
  before: null,
  after: null,
  ...change,
});

test("a move back to review is named after where it starts", () => {
  expect(moveLabel("NEW", "UNDER_REVIEW")).toBe("Start the review");
  expect(moveLabel("REVIEWED", "UNDER_REVIEW")).toBe("Back to review");
  expect(moveLabel("CLOSED", "UNDER_REVIEW")).toBe("Reopen the case");
});

test("the history reads as sentences", () => {
  expect(eventText(event({ action: "shared", person: "Bob" }))).toBe("shared the case with Bob");
  expect(eventText(event({ action: "status_changed", before: "NEW", after: "UNDER_REVIEW" }))).toBe(
    "moved the case from New to Under review",
  );
});

test("only case filters reach the server", () => {
  const params = new URLSearchParams("q=a&status=NEW&status=CLOSED&risk=LOW&page=2");
  expect(caseQuery(params)).toBe("q=a&status=NEW&status=CLOSED&offset=25&limit=25");
});
