"""Reconcile official archive against immutable historical revisions."""
from contextlib import contextmanager
from .pick3_download import download_api, download_recent, merge_results, URL, SCRAPER_URL
from datetime import timedelta
import json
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


def synchronize(database=None, *, recovery=None):
    database = database or Database()
    with database.transaction() as conn:
        game = conn.execute("""SELECT g.id FROM lottery.games g JOIN lottery.jurisdictions j
            ON j.id=g.jurisdiction_id WHERE j.code='US-FL' AND g.code='pick3'""").fetchone()
        if game is None:
            raise RuntimeError("Pick 3 catalog missing")
        gid = game["id"]
        latest = conn.execute("SELECT max(draw_date) AS latest FROM lottery.current_draw_results WHERE game_id=%s", (gid,)).fetchone()["latest"]
    start = latest - timedelta(days=1) if latest else None
    if recovery is None:
        api, recent = download_api(start), download_recent()
    else:
        api, recent = download_api(*recovery, allow_empty=True), {}
        if not api:
            return 0, recovery[1]
    records = merge_results(api, recent)
    changed = 0
    with database.transaction() as conn:
        conn.execute("SELECT lottery.lock_historical_write()")
        adapter = TransactionDatabase(conn)
        repo = PostgresHistoricalResultsRepository(adapter)
        publisher = PostgresHistoricalPublicationService(adapter)
        for (day, period), values in sorted(records.items()):
            key = HistoricalDrawKey("US-FL", "pick3", day, period)
            old = conn.execute("""SELECT revision_id, verification_status, bonus_status,
                lottery.result_document_v1(revision_id) AS document
                FROM lottery.current_draw_results WHERE game_id=%s AND draw_date=%s AND draw_period=%s""", (gid,day,period)).fetchone()
            identity = day, period
            sources = []
            if identity in api:
                sources.append({"url":URL,"numbers":list(api[identity])})
            if identity in recent:
                sources.append({"url":SCRAPER_URL,"numbers":list(recent[identity][:3]),"fireball":recent[identity][3]})
            verification = VerificationStatus.RECONCILED if len(sources)==2 else VerificationStatus.UNVERIFIED
            if old:
                pools = {p["code"]:tuple(p["values"]) for p in old["document"]["pools"]}
                if pools["main"] != values[:3]:
                    raise ValueError(f"Stored result conflicts with providers: {day} {period}")
                if "fireball" in pools:
                    if len(values)==4 and pools["fireball"] != values[3:]:
                        raise ValueError(f"Stored Fireball conflicts: {day} {period}")
                    continue
                if len(values)==3 or old["bonus_status"]=="not_applicable":
                    continue
                verification = VerificationStatus(old["verification_status"])
            pools = [HistoricalNumberPool("main", NumberRole.MAIN, values[:3])]
            if len(values)==4:
                pools.append(HistoricalNumberPool("fireball", NumberRole.BONUS, values[3:]))
            result = HistoricalResult(key, tuple(pools), BonusState.PRESENT if len(values)==4 else BonusState.UNKNOWN)
            draw = repo.find_draw(key)
            if draw is None:
                order = conn.execute("SELECT period_order FROM lottery.draws WHERE game_id=%s AND draw_period=%s ORDER BY draw_date DESC LIMIT 1",(gid,period)).fetchone()
                draw = repo.ensure_draw(game_id=gid,key=key,period_order=order["period_order"] if order else (1 if period=="midday" else 2),timezone="America/New_York")
            revision = repo.create_draft_revision(draw_id=draw.draw_id,result=result,
                verification_status=verification,
                bonus_status=BonusStatus.RECONCILED if len(values)==4 else BonusStatus.UNKNOWN,
                revision_reason=json.dumps({"sources":sources,"fireball_independently_verified":False}))
            publisher.publish(revision.revision_id,basis=PublicationBasis.AUTO)
            changed += 1
    return changed,max(day for day,period in records)

if __name__ == "__main__":
    print(synchronize())
