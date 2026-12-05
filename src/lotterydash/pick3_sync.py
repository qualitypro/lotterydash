"""Reconcile official archive against immutable historical revisions."""
from contextlib import contextmanager
from .pick3_download import download
from .persistence.connection import Database
from .persistence.historical_models import (
    HistoricalDrawKey, HistoricalResult, HistoricalNumberPool,
    NumberRole, BonusState, BonusStatus, VerificationStatus,
)
from .persistence.repositories.historical_results import PostgresHistoricalResultsRepository
from .persistence.historical_publication import PostgresHistoricalPublicationService, PublicationBasis


class TransactionDatabase:
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def transaction(self):
        yield self.connection


def synchronize(database=None):
    records = download()
    database = database or Database()
    changed = 0
    with database.transaction() as conn:
        conn.execute("SELECT lottery.lock_historical_write()")
        game = conn.execute("""
            SELECT g.id FROM lottery.games g JOIN lottery.jurisdictions j
            ON j.id=g.jurisdiction_id WHERE j.code='US-FL' AND g.code='pick3'
        """).fetchone()
        if game is None:
            raise RuntimeError("Pick 3 catalog missing")
        adapter = TransactionDatabase(conn)
        repo = PostgresHistoricalResultsRepository(adapter)
        publisher = PostgresHistoricalPublicationService(adapter)
        existing = conn.execute("""
            SELECT draw_date, draw_period, result_checksum, verification_status, bonus_status
            FROM lottery.current_draw_results WHERE game_id=%s
        """, (game["id"],)).fetchall()
        current = {(row["draw_date"], row["draw_period"]): row for row in existing}
        import json
        for (day, period), values in sorted(records.items()):
            key = HistoricalDrawKey("US-FL", "pick3", day, period)
            result = HistoricalResult(key, (
                HistoricalNumberPool("main", NumberRole.MAIN, values[:3]),
                HistoricalNumberPool("fireball", NumberRole.BONUS, values[3:]),
            ), BonusState.PRESENT)
            checksum = conn.execute("SELECT lottery.result_checksum_v1(%s::jsonb) AS checksum",
                                    (json.dumps(result.canonical_document()),)).fetchone()["checksum"]
            old = current.get((day, period))
            if old and old["result_checksum"].strip() == checksum and old["verification_status"] in ("official", "reconciled") and old["bonus_status"] in ("official", "reconciled"):
                continue
            draw = repo.find_draw(key)
            if draw is None:
                draw = repo.ensure_draw(game_id=game["id"], key=key,
                    period_order=1 if period == "midday" else 2,
                    timezone="America/New_York")
            revision = repo.create_draft_revision(draw_id=draw.draw_id, result=result,
                verification_status=VerificationStatus.OFFICIAL,
                bonus_status=BonusStatus.OFFICIAL,
                revision_reason="Florida Lottery official Pick 3 history PDF")
            publisher.publish(revision.revision_id, basis=PublicationBasis.AUTO)
            changed += 1
    return changed, max(day for day, _ in records)


if __name__ == "__main__":
    print(synchronize())
