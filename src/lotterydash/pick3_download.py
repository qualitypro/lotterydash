"""DrawAnalytics Pick 3 JSON acquisition."""
import json
from datetime import date, datetime, timedelta
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

URL = "https://www.drawanalytics.com/api/v1/florida/fl_pick3/results"

def download(start=None):
    today = datetime.now(ZoneInfo("America/New_York")).date()
    start = start or today - timedelta(days=30)
    records = {}
    offset = 0
    while True:
        url = URL + "?" + urlencode(dict(start_date=start.isoformat(), end_date=today.isoformat(), limit=50, offset=offset))
        with urlopen(Request(url, headers={"Accept":"application/json","User-Agent":"LotteryDash/0.1"}), timeout=30) as response:
            raw = response.read(2000001)
        if len(raw) > 2000000:
            raise ValueError("API response too large")
        payload = json.loads(raw)
        meta = payload["meta"]
        rows = payload["data"]
        if payload["success"] is not True or meta["state"] != "FL" or meta["game"] != "fl_pick3" or not isinstance(rows,list) or meta["offset"] != offset:
            raise ValueError("Unexpected API response")
        for row in rows:
            day = date.fromisoformat(row["draw_date"])
            period = row["draw_time"]
            digits = row["numbers"]
            if not start <= day <= today or period not in ("midday","evening") or len(digits)!=3 or any(type(n) is not int or not 0<=n<=9 for n in digits):
                raise ValueError("Invalid Pick 3 record")
            key = day, period
            if key in records:
                raise ValueError("Duplicate API drawing")
            records[key] = tuple(digits)
        offset += len(rows)
        if offset >= meta["total"]:
            break
        if not rows:
            raise ValueError("Incomplete API pagination")
    if not records:
        raise ValueError("No Pick 3 results returned")
    return records

if __name__ == "__main__":
    records = download()
    print(f"DrawAnalytics: {len(records)} drawings; latest {max(d for d,p in records)}")
