"""Writes samples/messy_logins.csv. Every row is made up. The expected counts are known here, by
construction, and are asserted by tests/contract/test_messy_sample.py and written in the README.

Run once:  python tools/make_messy_sample.py
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "samples" / "messy_logins.csv"

GOOD = [
    "priya,2026-11-23 09:15:00,Chennai,true",
    "priya,2026-11-23 09:15:00,Chennai,true",  # identical to the row above: both are kept
    *["ravi,2026-11-23 10:00,Madurai,false"] * 5,  # five identical failures, no seconds
    "anitha,23/11/2026 11:30,Bangalore,yes",  # day-first date, alias city
    "deepak,2026-11-23T06:00:00Z,Coimbatore,1",
    'meena,2026-11-23T12:00:00+05:30,"Chennai, India",true',
    "kumar,2026-11-23 13:00,Atlantis,true",  # unknown city
    "lakshmi,2026-11-23 13:05,Gotham,false",  # unknown city
    '"<img src=x onerror=alert(1)>",2026-11-23 14:00,Chennai,true',  # hostile username
    '"=HYPERLINK(""http://evil.example"",""click"")",2026-11-23 14:01,Chennai,false',
    '"\'; DROP TABLE event; --",2026-11-23 14:02,Chennai,true',
    "Jose\u0301,2026-11-23 14:03,Chennai,true",  # decomposed accent, stored NFC
    "ana,2026-11-23 16:00:15.250,Chennai,TRUE",
    "bala,2026-11-24 00:30,Mumbai,false",
    "bala,2026-11-24 00:31,Mumbai,false",
    "bala,2026-11-24 00:32,Mumbai,false",
    "chitra,24/11/2026 02:15:30,Hyderabad,success",
    'dev,2026-11-24 03:00,"Delhi",failed',
    "dev,2026-11-24 03:01,Noida,failed",
    "eesha,2026-11-24 04:00,Kolkata,no",
    "farid,2026-11-24 04:01,Chennai,0",
]
BAD = [
    "nina,2026-11-23 15:00,Chennai",  # too few fields
    "",  # blank line
    'omar,2026-11-23 15:01,Chen"nai,true',  # stray quote
    ",2026-11-23 15:02,Chennai,true",  # empty user
    '"bad\x07name",2026-11-23 15:03,Chennai,true',  # control character (BEL) in user
    "x" * 257 + ",2026-11-23 15:04,Chennai,true",  # user too long
    "pia,2026-02-30 10:00,Chennai,true",  # not a real date
    "quinn,2026-11-23,Chennai,true",  # no time of day
    "ravi2,2026-11-23 15:05,Chennai,maybe",  # success not recognised
    "sam,2026-11-23 15:06,,true",  # empty city
    'tara,2026-11-23 15:07,"Chen\x07nai",true',  # control character (BEL) in city
    "uma,2026-11-23 15:08 +25:00,Chennai,true",  # offset out of range
    "vik,1969-12-31 23:00,Chennai,true",  # before 1970
    "wes,yesterday,Chennai,true",  # not a time
    "xia,2026-11-23 15:09,Chennai,true,extra",  # too many fields
    "yan,2026-11-23 24:00,Chennai,true",  # hour 24
    "priya\u200b,2026-11-23 15:10,Chennai,true",  # zero-width space: a look-alike of priya
]
EXPECTED = {"records": 42, "accepted": 25, "rejected": 17, "skipped": 0, "unknown_city": 2}

# Interleave bad rows among the good ones so line numbers are not a simple pattern.
rows: list[str] = []
bad = iter(BAD)
for i, row in enumerate(GOOD):
    rows.append(row)
    if i % 3 == 1:
        nxt = next(bad, None)
        if nxt is not None:
            rows.append(nxt)
rows.extend(bad)

if not (len(GOOD) == 25 and len(BAD) == 17 and len(rows) == 42):
    raise SystemExit("sample counts changed: update EXPECTED, the test and the README")

if __name__ == "__main__":
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(("user,time,city,success\n" + "\n".join(rows) + "\n").encode("utf-8"))
    print(f"wrote {OUT} ({len(rows)} records)")
