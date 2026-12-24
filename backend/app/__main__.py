"""Start the API and one worker with `uv run python -m app`."""

if __name__ == "__main__":
    import subprocess  # nosec B404
    import sys

    import uvicorn

    from app.settings import get_settings

    worker = subprocess.Popen(  # nosec B603: a fixed command, no outside input
        [sys.executable, "-m", "app.worker", "--with-parent"], stdin=subprocess.PIPE
    )
    try:
        # The address is fixed on purpose: other computers need HTTPS. See compose.production.yaml.
        uvicorn.run(
            "app.main:create_app",
            factory=True,
            host="127.0.0.1",
            port=get_settings().port,
            proxy_headers=False,
            server_header=False,
        )
    finally:
        if worker.stdin:
            worker.stdin.close()
        try:
            worker.wait(timeout=get_settings().analysis_timeout_seconds + 5)
        except subprocess.TimeoutExpired:
            worker.kill()
