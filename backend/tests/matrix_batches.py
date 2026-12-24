"""Who may call these endpoints. test_accounts.py checks that every endpoint is listed.

For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
"""

_RAW = {"Content-Type": "application/octet-stream"}

ROWS: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("POST", "/analyses/batch"): ({"json": {"names": ["a.eml"]}}, (401, 403, 201, 201)),
    ("POST", "/analyses/batch/csv"): (
        {"content": b"body\nHello Sam", "headers": _RAW},
        (401, 403, 201, 201),
    ),
    ("GET", "/batches"): ({}, (401, 403, 200, 200)),
    ("GET", "/batches/{batch_id}"): ({}, (401, 403, 404, 404)),
    ("GET", "/exports/batches/{batch_id}"): ({}, (401, 403, 404, 404)),
}
