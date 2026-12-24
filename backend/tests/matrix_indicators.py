"""Who may call these endpoints. test_accounts.py checks that every endpoint is listed.

For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
"""

ANALYSTS = (401, 403, 200, 200)
MISSING = (401, 403, 404, 404)

ROWS: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("GET", "/indicators"): ({}, ANALYSTS),
    ("GET", "/indicators/{indicator_id}"): ({}, MISSING),
    ("PATCH", "/indicators/{indicator_id}"): (
        {"json": {"classification": "benign", "reason": "x"}},
        MISSING,
    ),
    ("GET", "/analyses/{analysis_id}/indicators"): ({}, MISSING),
    ("GET", "/exports/indicators"): ({}, ANALYSTS),
    ("GET", "/allowlist"): ({}, ANALYSTS),
    # Refused because of the date, so one role does not get a conflict with the entry of another.
    ("POST", "/allowlist"): (
        {"json": {"domain": "example.org", "reason": "x", "expires_on": "2020-01-01"}},
        (401, 403, 422, 422),
    ),
    ("DELETE", "/allowlist/{entry_id}"): ({}, MISSING),
}
