"""Who may call these endpoints. test_accounts.py checks that every endpoint is listed.

For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
"""

ROWS: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("GET", "/rules"): ({}, (401, 200, 200, 200)),
    ("GET", "/quality"): ({}, (401, 200, 200, 200)),
}
