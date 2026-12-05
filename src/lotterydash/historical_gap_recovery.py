"""Conservative Pick 3 archive gap audit and bounded recovery."""
import argparse
from collections import defaultdict, Counter
from datetime import timedelta, date
from .persistence.connection import Database
from .pick3_sync import synchronize

def audit(database):
    with database.transaction() as conn:
        rows = conn.execute("""SELECT c.draw_date,c.draw_period,c.bonus_status
            FROM lottery.current_draw_results c JOIN lottery.games g ON g.id=c.game_id
            JOIN lottery.jurisdictions j ON j.id=g.jurisdiction_id
            WHERE g.code='pick3' AND j.code='US-FL' ORDER BY c.draw_date""").fetchall()
    if not rows:
        raise ValueError("No historical archive to audit")
    days = defaultdict(set)
    unknown = Counter()
    for row in rows:
        days[row["draw_date"]].add(row["draw_period"])
        if row["bonus_status"] == "unknown":
            unknown[row["draw_date"].year] += 1
    missing = []
    # Infer only interior gaps bounded by two complete days
    # in a locally established daily two-session schedule.
    full = {"midday","evening"}
    day = min(days) + timedelta(days=7)
    end = max(days) - timedelta(days=7)
    while day <= end:
        absent = full - days.get(day,set())
        if absent:
            before = [days.get(day-timedelta(days=i),set()) for i in range(1,8)]
            after = [days.get(day+timedelta(days=i),set()) for i in range(1,8)]
            if before.count(full)>=4 and after.count(full)>=4:
                missing.extend((day,period) for period in sorted(absent))
        day += timedelta(days=1)
    return missing, unknown

def windows(missing):
    dates = sorted({day for day,period in missing})
    if not dates:
        return
    start = end = dates[0]
    for day in dates[1:]:
        if day <= end+timedelta(days=1) and (day-start).days<30:
            end=day
        else:
            yield start,end
            start=end=day
    yield start,end

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--max-windows",type=int,default=20)
    args=parser.parse_args()
    db=Database()
    missing,unknown=audit(db)
    print("Candidate missing sessions:",len(missing))
    for day,period in missing:
        print(day,period)
    print("Unknown bonus status by year:",dict(sorted(unknown.items())))
    ranges=list(windows(missing))
    print("Recovery windows:",len(ranges))
    if not args.apply:
        print("Read-only audit; use --apply to recover candidates")
        return
    for start,end in ranges[:max(0,args.max_windows)]:
        print("Recovering",start,end,flush=True)
        changed,_=synchronize(db,recovery=(start,end))
        print("Published revisions:",changed,flush=True)
    remaining,_=audit(db)
    print("Remaining candidate missing sessions:",len(remaining))

if __name__=="__main__":
    main()
