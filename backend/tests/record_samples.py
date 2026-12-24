"""Records the expected result of every sample email."""

import json
from pathlib import Path

from app.engine.analyze import analyze
from app.engine.parsing.parser import NotAnEmailError
from app.qr.reader import read_qr_codes

SAMPLES = Path(__file__).parents[2] / "samples"


def current_results() -> dict[str, object]:
    results: dict[str, object] = {}
    for path in sorted(p for p in SAMPLES.rglob("*") if p.suffix in {".eml", ".msg"}):
        name = path.relative_to(SAMPLES).as_posix()
        try:
            result = analyze(path.read_bytes(), read_images=read_qr_codes)
        except NotAnEmailError as error:
            results[name] = {"refused": str(error)}
            continue
        results[name] = {
            "risk_class": result.risk_class.value,
            "score": result.score,
            "findings": {f.rule_id: f.points for f in result.findings},
            "warnings": [w.code for w in result.warnings],
        }
    return results


if __name__ == "__main__":
    text = json.dumps(current_results(), indent=2) + "\n"
    Path(__file__).with_name("expected_samples.json").write_text(
        text, encoding="utf-8", newline="\n"
    )
