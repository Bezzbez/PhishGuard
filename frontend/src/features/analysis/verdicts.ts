import type { VerdictKind } from "../../lib/api";

export const KINDS: readonly { id: VerdictKind; label: string; hint: string }[] = [
  { id: "phishing", label: "Phishing", hint: "it tries to steal something or gain access" },
  { id: "legitimate", label: "Legitimate", hint: "it is what it claims to be" },
  { id: "spam", label: "Spam", hint: "unwanted advertising, but not an attack" },
  { id: "unsure", label: "Not sure", hint: "someone else should look at it" },
];

export const kindLabel = (kind: VerdictKind) => KINDS.find((k) => k.id === kind)?.label ?? kind;
