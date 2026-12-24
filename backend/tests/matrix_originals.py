"""Who may call these endpoints. test_accounts.py checks that every endpoint is listed.

For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
"""

ROWS: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("GET", "/retention"): ({}, (401, 403, 200, 200)),
    ("GET", "/analyses/{analysis_id}/original"): ({}, (401, 403, 404, 404)),
    ("POST", "/analyses/{analysis_id}/examinations"): ({"json": {}}, (401, 403, 404, 404)),
    ("DELETE", "/analyses/{analysis_id}/original"): ({}, (401, 403, 404, 404)),
}
