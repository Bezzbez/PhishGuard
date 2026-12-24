"""Shortens a result before it is saved. The whole email is never stored."""

from app.engine.models import AnalysisResult, Place

MAX_CHARS = 2000
_OPENING = 300
_AROUND = 160
_GAP = "\n[…]\n"


def _keep(text: str, marks: list[str]) -> str:
    """The opening and the passages around the evidence, up to MAX_CHARS in total."""
    spans = [(0, min(_OPENING, len(text)))]
    for mark in marks:
        start = text.find(mark)
        if start >= 0:
            end = start + len(mark)
            spans.append((max(0, start - _AROUND), min(len(text), end + _AROUND)))
    # Strongest evidence comes first, so take spans in order until the budget is used.
    chosen: list[tuple[int, int]] = []
    budget = MAX_CHARS
    for start, end in spans:
        if end - start <= budget:
            chosen.append((start, end))
            budget -= end - start
    merged: list[tuple[int, int]] = []
    for start, end in sorted(chosen):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return _GAP.join(text[a:b].strip() for a, b in merged) + (
        _GAP.rstrip() if merged and merged[-1][1] < len(text) else ""
    )


def shorten(result: AnalysisResult) -> AnalysisResult:
    marks = [
        item.mark
        for finding in result.findings
        for item in finding.evidence
        if item.place is Place.BODY and item.mark
    ]
    text = _keep(result.email.text, marks)
    email = result.email.model_copy(
        update={
            "text": text,
            "text_shortened": result.email.text_shortened or text != result.email.text.strip(),
        }
    )
    return result.model_copy(update={"email": email})
