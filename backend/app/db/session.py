from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session, sessionmaker

type Sessions = sessionmaker[Session]


def make_sessions(url: URL) -> Sessions:
    # Parameters could hold addresses, so they never appear in error messages.
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    return sessionmaker(engine, expire_on_commit=False)
