"""Who may call these endpoints. test_accounts.py checks that every endpoint is listed.

For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
"""

ROWS: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("GET", "/stats"): ({}, (401, 403, 200, 200)),
    ("GET", "/exports/stats"): ({}, (401, 403, 200, 200)),
    ("GET", "/status"): ({}, (401, 403, 403, 200)),
}
