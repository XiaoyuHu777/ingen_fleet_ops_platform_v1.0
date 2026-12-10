"""Verify that failed reconciliation transactions do not stop the worker."""

from threading import Event

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from services.controller import worker


def test_worker_retries_after_failed_tick_and_rolls_back_uncommitted_changes(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    engine = create_engine("sqlite:///:memory:")
    stop = Event()
    attempts = 0

    def tick(db: Session) -> bool:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            db.execute(text("INSERT INTO assignments VALUES ('failed tick')"))
            db.execute(text("SELECT * FROM unavailable_table"))

        stop.set()
        db.execute(text("INSERT INTO assignments VALUES ('successful retry')"))
        db.commit()
        return True

    monkeypatch.setattr(worker, "tick", tick)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE assignments (result TEXT)"))

        worker.run_worker(engine, stop, interval=0)

        assert attempts == 2
        assert "Rollout worker database unavailable: OperationalError" in caplog.text
        with engine.connect() as connection:
            rows = connection.scalars(text("SELECT result FROM assignments")).all()
        assert rows == ["successful retry"]
    finally:
        engine.dispose()
