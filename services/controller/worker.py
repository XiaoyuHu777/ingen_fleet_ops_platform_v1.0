"""Elect an exclusive PostgreSQL reconciliation worker across controller replicas."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event

from sqlalchemy import Engine, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.controller.engine import tick
from services.registry.rollout_store import LEADER_LOCK

LOGGER = logging.getLogger(__name__)


@contextmanager
def leadership(connection: Connection) -> Iterator[bool]:
    if connection.dialect.name != "postgresql":
        yield True
        return
    leader = bool(connection.scalar(select(func.pg_try_advisory_lock(LEADER_LOCK))))
    connection.commit()
    try:
        yield leader
    finally:
        if leader and not connection.invalidated:
            try:
                connection.rollback()
                connection.execute(select(func.pg_advisory_unlock(LEADER_LOCK)))
                connection.commit()
            except SQLAlchemyError:
                connection.invalidate()
                raise


def run_worker(engine: Engine, stop: Event, interval: float) -> None:
    while not stop.is_set():
        try:
            with engine.connect() as connection, leadership(connection) as leader:
                if leader:
                    LOGGER.info("Rollout worker acquired PostgreSQL leadership")
                    while not stop.is_set():
                        # A Session bound to the elected backend ends its transaction
                        # on every tick; the session advisory lock outlives that commit.
                        with Session(bind=connection, expire_on_commit=False) as db:
                            tick(db)
                        stop.wait(interval)
        except SQLAlchemyError as error:
            LOGGER.warning(
                "Rollout worker database unavailable: %s", type(error).__name__
            )
        stop.wait(interval)
