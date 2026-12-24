"""Health check: `python -m app.worker.check` succeeds while a worker is running."""

if __name__ == "__main__":
    from app.db.session import make_sessions
    from app.services import status
    from app.settings import get_settings

    with make_sessions(get_settings().database_url())() as db:
        raise SystemExit(0 if status.read(db).worker_running else 1)
