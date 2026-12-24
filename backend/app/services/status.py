"""Is every part of PhishGuard working? For administrators."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import Job, WorkerStatus
from app.engine.analyze import ENGINE_VERSION
from app.engine.config import load_config

HEARTBEAT = timedelta(seconds=10)
# Three missed heartbeats.
_SILENCE = 3 * HEARTBEAT


@dataclass(frozen=True)
class Status:
    worker_running: bool
    # None when no worker has ever started.
    worker_seen_at: datetime | None
    waiting: int
    oldest_waiting_since: datetime | None
    engine_version: str
    rules_version: str


def beat(db: Session) -> None:
    """Called by the worker while it runs."""
    now = datetime.now(UTC)
    row = insert(WorkerStatus).values(id=1, seen_at=now)
    db.execute(row.on_conflict_do_update(index_elements=[WorkerStatus.id], set_={"seen_at": now}))
    db.commit()


def read(db: Session) -> Status:
    seen = db.scalar(select(WorkerStatus.seen_at))
    waiting, oldest = db.execute(
        select(func.count(), func.min(Job.created_at)).where(Job.status == "queued")
    ).one()
    return Status(
        worker_running=seen is not None and seen > datetime.now(UTC) - _SILENCE,
        worker_seen_at=seen,
        waiting=waiting,
        oldest_waiting_since=oldest,
        engine_version=ENGINE_VERSION,
        rules_version=load_config().version,
    )
