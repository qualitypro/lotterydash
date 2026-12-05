"""DrawAnalytics Pick 3 JSON acquisition."""
import json
from datetime import date, datetime, timedelta
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

URL = "https://www.drawanalytics.com/api/v1/florida/fl_pick3/results"

def download_api(start=None, end=None, *, allow_empty=False):
    today = datetime.now(ZoneInfo("America/New_York")).date()
    start = start or today - timedelta(days=30)
    end = end or today
    if not start <= end <= today:
        raise ValueError('Invalid API date window')
    records = {}
    offset = 0
    while True:
        url = URL + "?" + urlencode(dict(start_date=start.isoformat(), end_date=end.isoformat(), limit=50, offset=offset))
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
            if not start <= day <= end or period not in ("midday","evening") or len(digits)!=3 or any(type(n) is not int or not 0<=n<=9 for n in digits):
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
    if not records and not allow_empty:
        raise ValueError("No Pick 3 results returned")
    return records


from html.parser import HTMLParser
import re

SCRAPER_URL = "https://scratchcheck.com/us/fl/draw-games/pick-3"

class ResultTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag == "td" and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
            self.cell = None

def parse_recent(html, today):
    parser = ResultTable()
    parser.feed(html)
    records = {}
    for row in parser.rows:
        if len(row) != 3 or row[1].lower() not in ("midday", "evening"):
            continue
        day = datetime.strptime(row[0], "%a, %B %d, %Y").date()
        match = re.fullmatch(r"([0-9])\s+([0-9])\s+([0-9])\s+([0-9])\s+Fireball", row[2], re.I)
        if not match or day > today:
            raise ValueError("Invalid recent drawing row")
        key = day, row[1].lower()
        value = tuple(map(int, match.groups()))
        if key in records and records[key] != value:
            raise ValueError("Conflicting scraper rows")
        records[key] = value
    if not records:
        raise ValueError("No recognizable recent results table")
    return records

def download_recent():
    request = Request(SCRAPER_URL, headers={"User-Agent":"LotteryDash/0.1","Accept":"text/html"})
    with urlopen(request, timeout=30) as response:
        raw = response.read(4000001)
    if len(raw) > 4000000:
        raise ValueError("Recent results page too large")
    return parse_recent(raw.decode("utf-8"), datetime.now(ZoneInfo("America/New_York")).date())

def merge_results(api, recent):
    merged = dict(api)
    for key, values in recent.items():
        if key in merged and merged[key][:3] != values[:3]:
            raise ValueError(f"Providers disagree on {key}")
        merged[key] = values
    return merged

def download(start=None):
    return merge_results(download_api(start), download_recent())

if __name__ == "__main__":
    records = download()
    for (day, period), values in sorted(records.items()):
        print(day, period, "".join(map(str, values[:3])),
              "Fireball:", values[3] if len(values)==4 else "unknown")
    print(f"Combined: {len(records)} drawings")
