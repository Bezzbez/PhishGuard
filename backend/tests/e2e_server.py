"""Serves the app for the browser tests, on a throwaway database with one user per role."""

if __name__ == "__main__":
    # Every isolated analysis process loads this file again. Importing only here keeps them fast.
    import os
    import threading
    from pathlib import Path

    import uvicorn
    from psycopg import sql
    from pydantic import SecretStr

    from app import main
    from app.db.admin import connect, ensure_app_role, migrate
    from app.db.models import Role
    from app.db.session import make_sessions
    from app.settings import Settings
    from app.worker.run import serve
    from tests.conftest import add_user

    # Several people can run browser tests at once, each with their own port and build.
    port = int(os.environ.get("E2E_PORT", "8319"))
    if web := os.environ.get("E2E_WEB"):
        main._WEB = Path(web)
    base = Settings()
    settings = base.model_copy(
        update={
            "db_name": f"phishguard_e2e_{port}",
            # Several browsers sign in and upload as the same person at the same moment.
            "login_max_per_account_and_ip": 1000,
            "login_max_per_ip": 1000,
            "max_open_jobs_per_user": 1000,
            "port": port,
            "secret_key": SecretStr("only for tests, not a secret"),
        }
    )
    owner = base.database_url(owner=True)
    ensure_app_role(owner, base.db_app_password.get_secret_value())
    name = sql.Identifier(settings.db_name)
    with connect(owner) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
    migrate(settings.database_url(owner=True))
    with make_sessions(settings.database_url())() as db:
        for role in Role:
            add_user(db, role)
    stop = threading.Event()
    sessions = make_sessions(settings.database_url())
    threading.Thread(target=serve, args=(sessions, settings, stop)).start()
    try:
        uvicorn.run(main.create_app(settings), host="127.0.0.1", port=settings.port)
    finally:
        stop.set()
