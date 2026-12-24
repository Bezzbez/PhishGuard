"""The worker: takes jobs from the queue and runs each one in an isolated process."""

import logging
import threading
import time
from collections.abc import Callable

from psycopg import errors
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.db.models import Job
from app.db.session import Sessions
from app.engine.models import AnalysisResult, InputType
from app.engine.parsing.parser import EmbeddedNotFoundError, NotAnEmailError
from app.services import analyses, batches, indicators, jobs, lookups, originals, status
from app.services.isolation import AnalysisCrashedError, AnalysisTimeoutError, run_isolated
from app.services.lookups import Lookups
from app.settings import Settings

_UNCHECKED = ("analysis_failed", "The email could not be analyzed. Treat it as unchecked.")

log = logging.getLogger("phishguard.worker")

type Runner = Callable[[Settings, Job, Lookups], AnalysisResult]


def isolated(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
    return run_isolated(
        job.email or b"",
        InputType(job.input_type),
        limits=settings.limits(),
        trusted=settings.trusted_ids(),
        embedded_index=job.embedded_index,
        timeout=settings.analysis_timeout_seconds,
        dns_servers=found.dns_servers,
        known=found.known,
    )


def run_once(sessions: Sessions, settings: Settings, run: Runner = isolated) -> bool:
    """Handle one job. Returns False when nothing is waiting."""
    with sessions() as db:
        job = jobs.claim(db, settings)
        if job is None:
            return False
        found = lookups.load(db)
        # Detach the job, so no connection is held during the analysis.
        db.expunge(job)
    problem: tuple[str, str] | None = None
    result: AnalysisResult | None = None
    try:
        result = run(settings, job, found)
    except NotAnEmailError as error:
        problem = ("not_an_email", str(error))
    except EmbeddedNotFoundError as error:
        problem = ("embedded_not_found", str(error))
    except AnalysisTimeoutError:
        seconds = f"{settings.analysis_timeout_seconds:g}"
        problem = (
            "analysis_timeout",
            f"The analysis was stopped after {seconds} seconds. Treat the email as unchecked.",
        )
    except AnalysisCrashedError as error:
        log.error("analysis failed: job=%s type=%s", job.id, error)
        problem = _UNCHECKED
    with sessions() as db:
        if result is not None:
            try:
                jobs.finish(db, settings, job, result, found)
            except DBAPIError as error:
                # Refused because of what the email holds, so trying again cannot help.
                if not isinstance(error.orig, errors.DataError | errors.ProgramLimitExceeded):
                    raise
                db.rollback()
                log.error("result not saved: job=%s type=%s", job.id, type(error.orig).__name__)
                problem = _UNCHECKED
        if problem is not None:
            jobs.fail(db, job, *problem)
    log.info("job finished: job=%s outcome=%s", job.id, problem[0] if problem else "done")
    return True


def clean_up(sessions: Sessions, settings: Settings) -> None:
    with sessions() as db:
        analyses.delete_expired(db, settings.retention_days)
        jobs.forget_old(db)
        originals.delete_expired(db)
        indicators.forget_unseen(db)
        batches.delete_empty(db)


def _loop(sessions: Sessions, settings: Settings, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            if run_once(sessions, settings):
                continue
            stop.wait(0.3)
        except SQLAlchemyError as error:
            # The job stays in the table and is taken again later.
            log.error("database problem: type=%s", type(error).__name__)
            stop.wait(5)
        except Exception as error:
            log.error("unexpected problem: type=%s", type(error).__name__)
            stop.wait(5)


def serve(sessions: Sessions, settings: Settings, stop: threading.Event) -> None:
    threads = [
        threading.Thread(target=_loop, args=(sessions, settings, stop), name=f"worker-{i}")
        for i in range(settings.max_concurrent_analyses)
    ]
    for thread in threads:
        thread.start()
    log.info("worker ready")
    next_cleaning = next_beat = 0.0
    while not stop.wait(1):
        if time.monotonic() >= next_beat:
            next_beat = time.monotonic() + status.HEARTBEAT.total_seconds()
            try:
                with sessions() as db:
                    status.beat(db)
            except SQLAlchemyError as error:
                log.error("heartbeat failed: type=%s", type(error).__name__)
        if time.monotonic() >= next_cleaning:
            next_cleaning = time.monotonic() + 3600
            try:
                clean_up(sessions, settings)
            except SQLAlchemyError as error:
                log.error("clean-up failed: type=%s", type(error).__name__)
    for thread in threads:
        thread.join()
