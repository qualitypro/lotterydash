"""Official Florida Pick 3 archive acquisition."""
import re
import subprocess
from datetime import datetime
from urllib.request import urlopen
from zoneinfo import ZoneInfo

URL = "https://files.floridalottery.com/exptkt/pick3_winning-numbers-history.pdf"
LIMIT = 32 * 1024 * 1024
DIGITS = r"([0-9])\s*-\s*([0-9])\s*-\s*([0-9])\s+FB\s+([0-9])"
ROW = re.compile(r"\s*(\d{1,2}/\d{1,2}/\d{4})\s+" + DIGITS + r"\s+" + DIGITS + r"\s*")

def parse_archive(text, today):
    if "PICK 3" not in text or "Winning Numbers History" not in text:
        raise ValueError("Unexpected archive identity")
    records = {}
    for line in text.splitlines():
        match = ROW.fullmatch(line)
        if not match:
            if re.match(r"\s*\d{1,2}/\d{1,2}/\d{4}\s+\d\s*-", line):
                raise ValueError("Unrecognized drawing row: " + line[:100])
            continue
        day = datetime.strptime(match[1], "%m/%d/%Y").date()
        if day > today:
            raise ValueError("Future drawing")
        for period, offset in (("midday", 2), ("evening", 6)):
            key = (day, period)
            value = tuple(int(match[i]) for i in range(offset, offset + 4))
            if key in records and records[key] != value:
                raise ValueError("Conflicting drawing rows")
            records[key] = value
    if not records:
        raise ValueError("No complete Pick 3 drawings found")
    return records

def download():
    with urlopen(URL, timeout=30) as response:
        if response.geturl() != URL:
            raise ValueError("Unexpected archive redirect")
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT or not raw.startswith(b"%PDF-"):
        raise ValueError("Invalid archive PDF")
    text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=raw,
                          capture_output=True, check=True, timeout=60).stdout.decode("utf-8")
    return parse_archive(text, datetime.now(ZoneInfo("America/New_York")).date())

if __name__ == "__main__":
    records = download()
    print(f"Validated {len(records)} drawings; latest {max(day for day, _ in records)}")
