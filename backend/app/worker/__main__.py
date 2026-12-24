"""Start a worker with `uv run python -m app.worker`. `python -m app` starts one by itself."""

if __name__ == "__main__":
    # Every isolated analysis process loads this file again. Importing only here keeps them fast.
    import logging
    import signal
    import sys
    import threading

    from app.db.session import make_sessions
    from app.settings import get_settings
    from app.worker.run import serve

    logging.basicConfig(level=logging.INFO, format="WORKER:   %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if "--with-parent" in sys.argv:
        # The pipe closes when the API process ends, however it ends.
        def watch() -> None:
            sys.stdin.buffer.read()
            stop.set()

        threading.Thread(target=watch, daemon=True).start()
    settings = get_settings()
    serve(make_sessions(settings.database_url()), settings, stop)
