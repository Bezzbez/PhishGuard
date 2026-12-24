"""Keeps private data out of the access log."""

import logging


class NoQueryStrings(logging.Filter):
    """Searches can hold addresses and subjects, so log the path without its parameters."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, version, status = record.args
            record.args = (client, method, str(path).partition("?")[0], version, status)
        return True


def protect_access_log() -> None:
    logging.getLogger("uvicorn.access").addFilter(NoQueryStrings())
