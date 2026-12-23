"""Vizhi live, version 2: second laptops log in, this laptop watches.

Start on the MAIN laptop, inside the Vizhi folder:

    uv run python vizhi_live_v2.py --add-user friend1   make a practice account (password shown once)
    uv run python vizhi_live_v2.py --list-users         the account names
    uv run python vizhi_live_v2.py --remove-user friend1
    uv run python vizhi_live_v2.py                      start, continuing with the saved logins
    uv run python vizhi_live_v2.py --fresh              start with no logins (old ones kept in another
                                                        folder; accounts and device names are kept)

It starts:
  1. Vizhi for LIVE logins   http://127.0.0.1:8765   its own database, starts empty
  2. Vizhi for TEST logins   http://127.0.0.1:8766   its own database, starts with the sample
  3. Login Records           http://127.0.0.1:8780   the monitor, this laptop only
and the login pages for other laptops at the https address the monitor shows.

Version 2 adds: many devices at once, one practice account per person (only a salted scrypt hash is
kept), named devices, a High Risk banner, the learned order as a second opinion that never changes
the result, and the full evidence of a record on the monitor. Everything it keeps is in
data/live_mode_v2. Live and test logins are stored in different databases, so a test can never
change live results. The rules are Vizhi's own; this file only carries logins to them and shows the
answer. Typed passwords are compared and forgotten: never stored, printed, logged or sent on.
"""

import argparse
import csv
import hashlib
import hmac
import json
import math
import os
import re
import resource
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path

REPO = Path(__file__).resolve().parent
DEFAULT_DATA = REPO / "data" / "live_mode_v2"
KEPT_BY_FRESH = ("accounts.json", "devices.json", "code.txt")
IST = timezone(timedelta(hours=5, minutes=30))
LIVE_PORT, TEST_PORT, MONITOR_PORT, LOGIN_PORT = 8765, 8766, 8780, 8443
VIZHI = {"live": f"http://127.0.0.1:{LIVE_PORT}", "test": f"http://127.0.0.1:{TEST_PORT}"}
NEAREST_KM = 150  # farther than this from every known city: the place is "unknown", never guessed
MAX_PER_MINUTE = 90  # login requests from one address
RISK = {"High": 90, "Medium": 60, "Low": 30}  # fixed and visible; not a probability
EXTRA_RISK = 50  # new country, or a suspected shared source
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SCRYPT_N, SCRYPT_R, SCRYPT_P = 16384, 8, 1  # about 16 MB of memory for each check
SCRYPT_AT_ONCE = threading.Semaphore(4)  # at most 4 checks at once: about 64 MB
ACTIVE_SECONDS = 40  # a device is active if a page of it was heard from this recently
DEVICE_NAME_MOST = 30
COOKIE = "vizhi_device"
WORDS = ("amber", "basil", "cedar", "coral", "delta", "ember", "fable", "glade", "harbor", "indigo",
         "jasmine", "kestrel", "lantern", "lotus", "maple", "meadow", "nectar", "orchid", "pebble",
         "quartz", "raven", "saffron", "tamarind", "tulip", "umber", "velvet", "willow", "zephyr",
         "monsoon", "peacock", "mango", "banyan")


class Problem(Exception):
    """A plain message for the person at the page."""


def make_user_key(name: str) -> str:
    """Vizhi's own rule (engine/events.py): trimmed, lower case, NFC, no joiners."""
    key = unicodedata.normalize("NFC", name.strip().lower())
    for joiner in "\u200c\u200d":
        key = key.replace(joiner, "")
    return key


def write_private(path: Path, text: str) -> None:
    """Write a file only this user can read (600), replacing it in one step."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def make_data(data: Path) -> None:
    data.mkdir(parents=True, exist_ok=True)
    os.chmod(data, 0o700)


class Accounts:
    """Practice accounts. Only a salted scrypt hash of each password is kept, in accounts.json."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.users: dict[str, dict] = {}
        self.stamp: int | None = None
        salt = secrets.token_bytes(16)  # an unknown name is checked against this: the same work
        self.dummy = (salt, self.scrypt(secrets.token_urlsafe(18), salt))
        self.reload()

    @staticmethod
    def scrypt(password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                              maxmem=64 * 1024 * 1024, dklen=32)

    def reload(self) -> None:
        """Read the file again if it changed, so --add-user works while Vizhi live is running."""
        try:
            stamp = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            self.users, self.stamp = {}, None
            return
        if stamp != self.stamp:
            self.users = json.loads(self.path.read_text(encoding="utf-8"))["users"]
            self.stamp = stamp

    def save(self) -> None:
        write_private(self.path, json.dumps({"version": 1, "users": self.users}, indent=1))
        self.stamp = self.path.stat().st_mtime_ns

    def names(self) -> list[str]:
        with self.lock:
            self.reload()
            return sorted(u["name"] for u in self.users.values())

    def add(self, name: str) -> str:
        name = clean(name, "user name", 40)
        key = make_user_key(name)
        with self.lock:
            self.reload()
            if key in self.users:
                raise Problem(f"{name} already has an account. Remove it first: --remove-user {name}")
            password = "-".join(secrets.choice(WORDS) for _ in range(2)) + f"-{secrets.randbelow(900) + 100}"
            salt = secrets.token_bytes(16)
            self.users[key] = {"name": name, "salt": salt.hex(), "hash": self.scrypt(password, salt).hex(),
                               "scrypt": {"n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P},
                               "made": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")}
            self.save()
        return password

    def remove(self, name: str) -> bool:
        with self.lock:
            self.reload()
            if self.users.pop(make_user_key(name), None) is None:
                return False
            self.save()
            return True

    def check(self, name: str, password: str) -> bool:
        with self.lock:
            self.reload()
            entry = self.users.get(make_user_key(name))
        salt, want = (bytes.fromhex(entry["salt"]), bytes.fromhex(entry["hash"])) if entry else self.dummy
        with SCRYPT_AT_ONCE:
            got = self.scrypt(password, salt)
        return hmac.compare_digest(got, want) and entry is not None


class Devices:
    """Named devices. The cookie holds a random token; only its SHA-256 is kept, in devices.json."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.known: dict[str, dict] = {}
        self.heard: dict[str, tuple[float, str]] = {}  # token hash -> (when, which page)
        if path.exists():
            self.known = json.loads(path.read_text(encoding="utf-8"))["devices"]

    @staticmethod
    def digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def get(self, token: str | None) -> dict | None:
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token):
            return None
        return self.known.get(self.digest(token))

    def name(self, token: str | None, name: object, system: str) -> str:
        name = clean(name, "device name", DEVICE_NAME_MOST)
        with self.lock:
            entry = self.get(token)
            if entry is None:
                token = secrets.token_urlsafe(24)
                entry = {"first": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")}
                self.known[self.digest(token)] = entry
            entry.update(name=name, system=system)
            write_private(self.path, json.dumps({"version": 1, "devices": self.known}, indent=1))
        return token or ""

    def beat(self, token: str | None, page: str) -> bool:
        if self.get(token) is None:
            return False
        self.heard[self.digest(token or "")] = (time.monotonic(), page)
        return True

    def active(self) -> list[dict]:
        now = time.monotonic()
        out = [{"name": self.known[h]["name"], "system": self.known[h].get("system", ""), "page": page,
                "ago": round(now - when)}
               for h, (when, page) in list(self.heard.items())
               if now - when <= ACTIVE_SECONDS and h in self.known]
        return sorted(out, key=lambda d: d["name"].lower())


def load_places() -> list[dict]:
    with open(REPO / "data_seed" / "places.csv", encoding="utf-8") as f:
        return [{"city": r["city"], "country": r["country"], "lat": float(r["lat"]),
                 "lon": float(r["lon"])} for r in csv.DictReader(f)]


def km(a: float, b: float, c: float, d: float) -> float:
    a, b, c, d = map(math.radians, (a, b, c, d))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 6371 * 2 * math.asin(min(1.0, math.sqrt(h)))


def device_name(agent: str) -> str:
    system = next((name for key, name in (("iPhone", "iPhone"), ("iPad", "iPad"),
                  ("Android", "Android"), ("Windows", "Windows"), ("Mac OS X", "Mac"),
                  ("CrOS", "Chromebook"), ("Linux", "Linux")) if key in agent), "Unknown device")
    browser = next((name for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"),
                   ("Firefox/", "Firefox"), ("CriOS/", "Chrome"), ("Chrome/", "Chrome"),
                   ("Safari/", "Safari")) if key in agent), "unknown browser")
    return f"{system}, {browser}"


def get(mode: str, path: str) -> dict:
    with OPENER.open(VIZHI[mode] + path, timeout=15) as r:
        return json.load(r)


class Hub:
    """Carries each login to Vizhi exactly once and keeps the list the monitor shows."""

    def __init__(self, data: Path) -> None:
        self.accounts = Accounts(data / "accounts.json")
        self.devices = Devices(data / "devices.json")
        self.places = load_places()
        self.known = {p["city"] for p in self.places}
        self.lock = threading.Lock()
        self.log = data / "logins.jsonl"
        self.rows: list[dict] = []
        self.pending: dict[str, dict] = {}  # request id -> the record, so a retry sends the same one
        self.hits: dict[str, deque] = {}
        self.hits_lock = threading.Lock()
        if self.log.exists():
            for line in self.log.read_text(encoding="utf-8").splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue  # a half-written last line after a crash
        self.done = {r["key"]: r for r in self.rows}

    def allow(self, address: str) -> bool:
        now = time.monotonic()
        with self.hits_lock:
            q = self.hits.setdefault(address, deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= MAX_PER_MINUTE:
                return False
            q.append(now)
            return True

    def place(self, loc: object) -> tuple[str, str]:
        """(city for the rules, words for the monitor). An unknown place is never guessed."""
        if not isinstance(loc, dict):
            return "Location not shared", "Location not shared"
        try:
            lat, lon, acc = float(loc["lat"]), float(loc["lon"]), float(loc["acc"])
        except (KeyError, TypeError, ValueError):
            return "Location not shared", "Location not shared"
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= acc < 1e7):
            return "Location not shared", "Location not shared"
        far, best = min(((km(lat, lon, p["lat"], p["lon"]), p) for p in self.places),
                        key=lambda x: x[0])
        where = f"{lat:.2f}, {lon:.2f}"
        near = f"±{acc / 1000:.1f} km" if acc >= 1000 else f"±{acc:.0f} m"
        if far > NEAREST_KM:
            return f"Unknown place ({where})", f"No known city within {NEAREST_KM} km · {near}"
        return best["city"], f"{far:.0f} km from the city centre · {near}"

    def store(self, mode: str, key: str, record: dict, detail: dict) -> dict:
        """Send one login. The same key is stored once, however often it is sent."""
        key = f"{mode}-{key}"
        with self.lock:  # one at a time: the order on the monitor is the order Vizhi saw
            if key in self.done:
                return self.done[key]
            record = self.pending.setdefault(key, {**record, "event_id": key})
            req = urllib.request.Request(
                VIZHI[mode] + "/api/events", json.dumps(record).encode(),
                {"Content-Type": "application/json", "X-VIZHI-Request": "1"})
            try:
                with OPENER.open(req, timeout=15) as r:
                    answer = json.load(r)
            except urllib.error.HTTPError as e:
                self.pending.pop(key, None)
                try:
                    why = json.load(e).get("detail", "")
                except ValueError:
                    why = ""
                raise Problem(f"Vizhi did not accept this login. {why}".strip()) from e
            except (OSError, ValueError) as e:
                raise Problem("Vizhi did not answer. Try again.") from e
            try:
                event = answer["events"][0]["id"]
                original = get(mode, f"/api/events/{event}")["raw_text"]
                row = {"key": key, "mode": mode, "id": event,
                       **{k: record[k] for k in ("user", "city", "time", "success")},
                       "ip": record.get("ip") or "", "device": record.get("device_id") or "",
                       "original": original, **detail, **self.judge(mode, record, answer)}
            except (OSError, ValueError, KeyError) as e:  # stored, but not read back yet
                raise Problem("Vizhi did not answer. Try again.") from e
            self.pending.pop(key, None)
            self.rows.append(row)
            self.done[key] = row
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            return row

    def judge(self, mode: str, record: dict, answer: dict) -> dict:
        """Read Vizhi's own answer for this login and put it in one of three words."""
        user = urllib.parse.quote(make_user_key(record["user"]))
        found, evidence, alert_ids = [], [], []
        if answer["alerts"] or record["success"]:
            wanted = set(answer["alerts"])
            when = int(datetime.fromisoformat(record["time"]).replace(tzinfo=IST).timestamp() * 1000)
            for a in get(mode, f"/api/alerts?limit=500&user={user}")["items"]:
                # A burst alert holds only the failures. The login that got in after them is what
                # makes Vizhi call it High, so it must carry the same warning.
                got_in = (record["success"] and a["rule"] == "BURST" and a["level"] == "High"
                          and 0 <= when - a["last_ts"] <= 3_600_000
                          and f"then a successful login from {record['city']}" in a["fact"])
                if wanted & set(a["alert_ids"]) or got_in:
                    found.append(RISK[a["level"]])
                    alert_ids.append(a["id"])
                    name = {"BURST": "Many failed logins", "TWO_CITY": "Two far-apart cities",
                            "NIGHT": "Night login"}[a["rule"]]
                    evidence.append({"rule": name, "level": a["level"], "text": a["fact"],
                                     "link": f"{VIZHI[mode]}/#/alerts/{a['id']}"})
        for n in get(mode, f"/api/notices?limit=500&user={user}")["items"]:
            if n["event_id"] == answer["events"][0]["id"]:
                found.append(EXTRA_RISK)
                evidence.append({"rule": "New country", "level": "Notice", "text": n["text"],
                                 "link": f"{VIZHI[mode]}/#/"})
        if not record["success"]:
            for link in get(mode, "/api/cases?limit=1")["links"]:
                people = {u.lower() for u in link["users"]}
                if (record["user"].lower() in people and record["city"] == link["city"]
                        and link["first_local"] <= record["time"] <= link["last_local"]):
                    found.append(EXTRA_RISK)
                    evidence.append({"rule": "Suspected shared source", "level": "Notice",
                                     "text": link["reason"], "link": f"{VIZHI[mode]}/#/cases"})
        second = self.second_opinion(mode, user, record["user"], alert_ids)
        if not found:
            text = ("No threat detected." if record["success"]
                    else "Wrong password. No attack pattern so far.")
            return {"verdict": "Normal", "score": None, "evidence": [], "text": text, "second": second}
        score = max(found)
        return {"verdict": "High Risk" if score >= 90 else "Suspicious", "score": score,
                "evidence": evidence, "text": evidence[0]["text"], "second": second}

    def second_opinion(self, mode: str, user: str, shown: str, alert_ids: list[int]) -> dict:
        """Vizhi's learned order for the alert behind this login, in plain words. Shown on its
        own line; it never changes Normal, Suspicious or High Risk. Nothing here is invented:
        points are whole hundredths on the learned ranking scale (server/api_alerts.py), never a
        percentage or a chance of an attack."""
        if not alert_ids:
            return {"kind": "none", "text": "Not available: no alert to compare."}
        data = get(mode, f"/api/alerts?sort=learned&limit=500&user={user}")
        if data.get("learning_off"):
            return {"kind": "off", "text": data["learning_off"]}
        items = data["items"]
        mine = [(place, it) for place, it in enumerate(items, 1) if it["id"] in alert_ids]
        if not mine:
            return {"kind": "none", "text": "Not available: the alert is not in the learned order."}
        place, it = max(mine, key=lambda x: x[1].get("points") or 0)
        if it.get("still_learning"):
            return {"kind": "learning", "text": "Still learning this person: fewer than 10 earlier "
                    "logins, too little history to compare with."}
        if it.get("points") is None:
            return {"kind": "none", "text": "Not available: the learned order gave this alert no points."}
        return {"kind": "points", "points": it["points"],
                "text": f"{it['points'] / 100:.2f} points: how unusual this alert's strongest login is "
                        f"next to {shown}'s own earlier logins (higher is more unusual; a ranking "
                        f"scale, not a chance of an attack). Place {place} of {len(items)} in "
                        f"{shown}'s learned order. It does not change the result."}

    def live(self, form: dict, address: str, agent: str, device: dict) -> dict:
        user = clean(form.get("user"), "user name", 40)
        password = form.get("password")
        if not isinstance(password, str) or not password or len(password) > 200:
            raise Problem("Type the password.")
        ok = self.accounts.check(user, password)  # an unknown name costs the same and fails the same
        del password
        city, words = self.place(form.get("loc"))
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")  # this laptop's clock, not the sender's
        system = device_name(agent)
        return self.store("live", key_of(form), {
            "user": user, "city": city, "time": now, "success": ok, "ip": address,
            "device_id": f"{device['name']} · {system}"}, {"place": words, "device_name": device["name"]})

    def test(self, form: dict) -> dict:
        user = clean(form.get("user"), "user name", 40)
        city = clean(form.get("city"), "city", 60)
        try:
            when = datetime.fromisoformat(str(form.get("time"))).replace(tzinfo=None)
        except ValueError as e:
            raise Problem("Choose a date and time.") from e
        if not isinstance(form.get("success"), bool):
            raise Problem("Choose whether the login succeeded.")
        record = {"user": user, "city": city, "time": when.strftime("%Y-%m-%d %H:%M:%S"),
                  "success": form["success"]}
        ip, device = str(form.get("ip") or "").strip(), str(form.get("device") or "").strip()[:60]
        if ip:
            try:
                record["ip"] = str(ip_address(ip))
            except ValueError as e:
                raise Problem("That IP address is not valid. Example: 203.0.113.7") from e
        if device:
            record["device_id"] = device
        return self.store("test", key_of(form), record,
                          {"place": "" if city in self.known else "City not on Vizhi's map",
                           "device_name": device})


def clean(value: object, name: str, most: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > most or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise Problem(f"Type a {name} (at most {most} characters).")
    return text


def key_of(form: dict) -> str:
    key = form.get("key")
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]{12,40}", key):
        raise Problem("This page is out of date. Reload it.")
    return key


def js_value(value: object) -> str:
    """A value placed inside a <script>: JSON, with < escaped so no text can end the script."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


CSS = """*{box-sizing:border-box}body{margin:0;background:#f3f4fa;color:#14152b;font:17px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:#fff;border-bottom:1px solid #dfe1ee;padding:0 24px;display:flex;gap:26px;align-items:center;min-height:62px;flex-wrap:wrap}
header strong{font-size:23px;letter-spacing:-.02em}header a{color:#50536b;text-decoration:none;padding:18px 0 15px;border-bottom:3px solid transparent}
header a[aria-current]{color:#3a2fa8;border-color:#3a2fa8;font-weight:650}
h1{margin:0;font-size:29px;letter-spacing:-.02em}h2{margin:0;font-size:20px}p{margin:6px 0 16px;color:#50536b}
.card{background:#fff;border:1px solid #dfe1ee;border-radius:16px;padding:24px}
label,.lab{display:block;font-size:15px;margin-bottom:14px}
input,select{display:block;width:100%;margin-top:5px;padding:10px 12px;font:inherit;color:inherit;background:#fff;border:1px solid #9498b3;border-radius:10px;min-height:46px}
button{padding:12px 18px;border:1px solid #3a2fa8;border-radius:10px;background:#3a2fa8;color:#fff;font:inherit;font-weight:650;cursor:pointer}
button.plain{background:#fff;color:#14152b;border-color:#c3c5da;font-weight:500}button.plain[aria-pressed=true]{background:#eeedfb;border-color:#3a2fa8;color:#3a2fa8;font-weight:650}
button:disabled{opacity:.6;cursor:default}:focus-visible{outline:3px solid #a9a2f2;outline-offset:2px}
.bad{color:#a81b26}.good{color:#0b6b41}.warn{color:#8a4b00}#out,#nout{min-height:26px;margin:16px 0 0;font-weight:650}
code{background:#eeedfb;padding:2px 7px;border-radius:5px}"""

LOGIN_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vizhi __TITLE__</title><style>__CSS__
main{max-width:__WIDE__px;margin:32px auto;padding:0 18px}.two{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}
.go{width:100%}.pre{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:22px}.pre button{text-align:left;padding:12px 14px}
.pre b{display:block}.pre span{font-size:14.5px;color:#50536b;font-weight:400}@media(max-width:620px){.two,.pre{grid-template-columns:1fr}}
.dev{font-size:15px;color:#50536b;margin:-4px 0 14px}
</style></head><body><header><strong>Vizhi</strong><nav style="display:flex;gap:26px"><a href="live"__L__>Live login</a><a href="test"__T__>Test login</a></nav></header><main>
<div class="card" id="naming" hidden><h1>Name this device</h1><p>Asked once. The name is shown on the main laptop next to each login from this device, for example "Friend 1 laptop".</p>
<form id="nf"><label>Device name<input id="dn" maxlength="30" autocomplete="off" required placeholder="Friend 1 laptop"></label><button class="go">Save name</button></form><div id="nout" role="status"></div></div>
<div class="card" id="page" hidden>"""

SEND_JS = """const $=i=>document.getElementById(i);
const newKey=()=>[...crypto.getRandomValues(new Uint8Array(12))].map(b=>b.toString(16).padStart(2,"0")).join("");
async function send(mode,body){const text=JSON.stringify(body);for(let n=0;n<5;n++){try{const r=await fetch("api/"+mode,{method:"POST",headers:{"Content-Type":"application/json"},body:text});
if(r.status>=500)throw new Error("busy");return await r.json()}catch{if(n<4)await new Promise(f=>setTimeout(f,500*2**n*(0.75+Math.random()*0.5)))}}
return{error:"The main laptop did not answer. Check that both laptops are on the same network."}}
function say(t,c){$("out").className=c;$("out").textContent=t}
const DEVICE=__DEVICE__;
if(DEVICE===null){$("naming").hidden=false;$("dn").focus();$("nf").onsubmit=async e=>{e.preventDefault();const r=await send("device",{name:$("dn").value});
if(r.error){$("nout").className="bad";$("nout").textContent=r.error;return}location.reload()}}
else{$("page").hidden=false;$("dev").textContent="This device: "+DEVICE;
const beat=()=>fetch("api/beat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({page:PAGE})}).catch(()=>{});beat();setInterval(beat,15000)}"""

LIVE_PAGE = LOGIN_HEAD + """<h1>Live login</h1>
<p>This is a real login test. Use the practice name and password you were given. Never type a password you use elsewhere.</p>
<p class="dev" id="dev"></p>
<form id="f"><label>User name<input id="u" autocomplete="off" autocapitalize="none" maxlength="40" required></label>
<label>Practice password<input id="p" type="password" autocomplete="off" required></label>
<div class="lab" id="where">When you sign in, your browser will ask to share your location. Your IP address, device and the time are also recorded.</div>
<button class="go" id="b">Sign in</button></form><div id="out" role="status"></div></div></main><script>const PAGE="live";__JS__
let last=null,at=0;
function locate(){if(last&&Date.now()-at<120000)return Promise.resolve(last);
if(!window.isSecureContext||!navigator.geolocation){$("where").textContent="This browser cannot share a location on this page. You can still sign in.";return Promise.resolve(null)}
return new Promise(done=>navigator.geolocation.getCurrentPosition(g=>{at=Date.now();last={lat:g.coords.latitude,lon:g.coords.longitude,acc:g.coords.accuracy};
$("where").textContent="Location shared, accurate to about "+Math.round(g.coords.accuracy)+" metres.";done(last)},
e=>{$("where").textContent=e.code===1?"Location was not allowed. You can still sign in; it is recorded as not shared.":"The location could not be found. You can still sign in.";done(null)},
{enableHighAccuracy:true,timeout:12000,maximumAge:60000}))}
$("f").onsubmit=async e=>{e.preventDefault();$("b").disabled=true;say("Signing in…","");
const body={key:newKey(),user:$("u").value,password:$("p").value,loc:await locate()};const r=await send("live",body);body.password="";
$("b").disabled=false;$("p").value="";$("p").focus();
if(r.error)return say(r.error,"bad");say(r.success?"Signed in at "+r.time.slice(11):"Wrong password",r.success?"good":"bad")};
</script></body></html>"""

TEST_PAGE = LOGIN_HEAD + """<h1>Test login</h1><p>Made-up logins for trying out attacks. They go to a separate database and never mix with live logins.</p>
<p class="dev" id="dev"></p>
<h2 style="margin-bottom:10px">Ready-made situations</h2><div class="pre" id="pre"></div>
<h2 style="margin-bottom:12px">Or make your own</h2><form id="f"><div class="two">
<label>User name<input id="u" value="bala" list="people" autocomplete="off" maxlength="40" required></label><datalist id="people">__PEOPLE__</datalist>
<label>Date and time<input id="t" type="datetime-local" step="1" required></label>
<label>City<select id="c">__CITIES__</select></label>
<label>IP address<input id="i" value="203.0.113.7" autocomplete="off"></label>
<label>Device<input id="d" value="Windows, Chrome" maxlength="60" autocomplete="off"></label>
<label>Result<select id="r"><option value="1">Succeeded</option><option value="">Failed</option></select></label>
<label>How many, one minute apart<select id="n"><option>1</option><option>2</option><option>3</option><option>5</option><option>10</option></select></label>
</div><button class="go" id="b">Send test login</button></form><div id="out" role="status"></div></div></main><script>const PAGE="test";__JS__
const NOW=__NOW__-Date.now(),pad=n=>String(n).padStart(2,"0");
const local=(mins,clock)=>{const x=new Date(Date.now()+NOW+19800000+mins*60000);const d=x.getUTCFullYear()+"-"+pad(x.getUTCMonth()+1)+"-"+pad(x.getUTCDate());
return d+"T"+(clock||pad(x.getUTCHours())+":"+pad(x.getUTCMinutes())+":"+pad(x.getUTCSeconds()))};
const add=(t,m)=>new Date(Date.parse(t+(t.length<17?":00":"")+"Z")+m*60000).toISOString().slice(0,19);
const L=(user,city,time,success,ip="203.0.113.7",device="Windows, Chrome")=>({user,city,time,success,ip,device});
const range=n=>[...Array(n).keys()];
const PRE=[["Normal login","bala signs in from Bengaluru",()=>[L("bala","Bengaluru",local(0),true,"198.51.100.20")]],
["Password guessing","5 wrong tries on naveen, then a success",()=>[...range(5).map(i=>L("naveen","Chennai",local(i-6),false)),L("naveen","Chennai",local(-1),true)]],
["Two far cities","manoj: Bengaluru, then Istanbul 20 minutes later",()=>[L("manoj","Bengaluru",local(-20),true,"198.51.100.20"),L("manoj","Istanbul",local(0),true)]],
["Night login","shalini signs in at 02:30",()=>[L("shalini","Madurai",local(0,"02:30:00"),true,"198.51.100.20")]],
["Patient thief","lakshmi's first login ever from Romania",()=>[L("lakshmi","Bucharest",local(0),true)]],
["One source, many people","4 accounts tried from Lagos",()=>["gokul","janani","mohan","revathi"].map((u,i)=>L(u,"Lagos",local(i-4),false))]];
async function run(list){document.querySelectorAll("button").forEach(b=>b.disabled=true);let sent=0;
for(const x of list){say("Sending "+(sent+1)+" of "+list.length+"…","");const r=await send("test",{key:newKey(),...x});if(r.error){say(r.error,"bad");break}sent++;if(list.length>1)await new Promise(f=>setTimeout(f,450))}
document.querySelectorAll("button").forEach(b=>b.disabled=false);if(sent===list.length)say(sent===1?"Sent. Look at the main laptop.":sent+" logins sent. Look at the main laptop.","good")}
for(const [name,text,make] of PRE){const b=document.createElement("button");b.type="button";b.className="plain";const h=document.createElement("b"),s=document.createElement("span");h.textContent=name;s.textContent=text;b.append(h,s);b.onclick=()=>run(make());$("pre").append(b)}
$("t").value=local(0);$("f").onsubmit=e=>{e.preventDefault();run(range(+$("n").value).map(i=>L($("u").value,$("c").value,add($("t").value,i),!!$("r").value,$("i").value,$("d").value)))};
</script></body></html>"""

MONITOR_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Login Records · Vizhi</title><style>__CSS__
main{max-width:1320px;margin:18px auto;padding:0 24px}header .r{margin-left:auto;font-size:15px;display:flex;gap:16px;align-items:center}header .r button{padding:7px 14px}
.top{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:16px;margin-bottom:16px}@media(max-width:900px){.top{grid-template-columns:1fr}}
#banner{display:flex;gap:18px;align-items:center;background:#b3131f;color:#fff;border-radius:16px;padding:16px 22px;margin-bottom:16px}
#banner[hidden]{display:none}#banner .what{flex:1;min-width:0}#banner b{font-size:24px;display:block;letter-spacing:-.01em}#banner span{display:block;font-size:17px;margin-top:2px}
#banner button{background:#fff;color:#8c0f19;border-color:#fff}#banner .more{font-weight:650}
@media (prefers-reduced-motion:no-preference){#banner{animation:flash .6s ease 3}@keyframes flash{50%{background:#e02433}}}
#now{border-width:2px}#now.High{border-color:#c81e2b;background:#fff5f5}#now.Suspicious{border-color:#c47a10;background:#fffaf0}#now.Normal{border-color:#2c8f63;background:#f4fbf7}
#now h1{font-size:33px;margin:4px 0}#now ul{margin:10px 0 0;padding-left:20px}#now li{margin:5px 0}.meta{font-size:15.5px;color:#50536b;margin:0}
.second{margin:10px 0 0;font-size:15.5px;color:#14152b}.second b{color:#3a2fa8}
.join p{margin:4px 0 8px}.join code{font-size:16px;word-break:break-all}.join ul{margin:6px 0 0;padding-left:20px}.join li{margin:2px 0}
.bar{display:flex;gap:8px;align-items:center;margin:4px 0 12px;flex-wrap:wrap}.bar h2{margin-right:10px}.bar .count{margin-left:auto;color:#50536b;font-size:15px}
.bar button{padding:7px 14px}.wrap{overflow-x:auto;padding:0}table{width:100%;border-collapse:collapse;font-size:15.5px}th{text-align:left;font-size:14px;color:#50536b;font-weight:600;padding:11px 14px;background:#f8f8fd}
td{padding:11px 14px;border-top:1px solid #e8e9f2;vertical-align:top}td small{display:block;color:#50536b;font-size:14px}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
tr.rec{cursor:pointer}tr.rec:hover{background:#f8f8fd}tr.rec[aria-expanded=true]{background:#eeedfb}
tr.detail td{background:#fbfbfe;border-top:0;padding:6px 22px 20px}.detail dl{display:grid;grid-template-columns:200px minmax(0,1fr);gap:8px 18px;margin:8px 0 0}
.detail dt{font-weight:650;color:#50536b}.detail dd{margin:0;overflow-wrap:anywhere;color:#14152b}.detail .ev{margin:0 0 6px;color:#14152b}.detail .links{margin-top:14px;font-size:13.5px}.detail .links a{margin-right:14px}
.tag{display:inline-block;border-radius:99px;padding:2px 11px;font-weight:650;font-size:14px;white-space:nowrap}.tHigh{background:#fde3e4;color:#a81b26}.tSuspicious{background:#fdeccd;color:#7c4300}.tNormal{background:#dcf3e7;color:#0b5f3a}
.tlive{background:#14152b;color:#fff}.ttest{background:#fff;color:#3a2fa8;box-shadow:inset 0 0 0 1.5px #3a2fa8}.empty{padding:34px;text-align:center;color:#50536b}
</style></head><body><header><strong>Login Records</strong><span class="r"><button class="plain" id="sound" aria-pressed="false">Sound on</button><span id="conn" role="status">Connecting…</span></span></header>
<main><section id="banner" role="alert" hidden><div class="what"><b id="bhead"></b><span id="bwhy"></span><span class="more" id="bmore"></span></div><button id="dismiss">Dismiss</button></section>
<div class="top"><section class="card" id="now" aria-live="polite"><p class="meta">Newest login</p><h1>Waiting for the first login</h1><p class="meta">It will appear here by itself.</p></section>
<section class="card join"><h2 id="active">Active devices: 0</h2><ul id="devs"></ul><p style="margin-top:14px">Other laptops open this address on the same network:</p><code id="url"></code>
<p style="margin-top:12px">Each person signs in with their own practice account.</p></section></div>
<div class="bar"><h2>Login records</h2><button class="plain" data-m="all" aria-pressed="true">All</button><button class="plain" data-m="live" aria-pressed="false">Live</button><button class="plain" data-m="test" aria-pressed="false">Test</button><span class="count" id="count"></span></div>
<div class="card wrap"><table><thead><tr><th>Type</th><th>Result</th><th>Person</th><th>Login</th><th>Time</th><th>Place</th><th>IP address</th><th>Device</th><th>Why</th></tr></thead><tbody id="rows"></tbody></table><div class="empty" id="empty">No logins yet.</div></div>
<p style="margin-top:14px;font-size:15px">Click a record to see its full evidence. Risk is a fixed scale set by the rule that matched: High 90, Medium 60, new country or shared source 50, Low 30. It is not a probability. The learned second opinion never changes the result. Each result is what Vizhi knew when the login arrived.</p></main><script>
const $=i=>document.getElementById(i);let mode="all",rows=[],base=null,open=null,alarms=[],sound=false,changed=true;
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e};
const cls=v=>v==="High Risk"?"High":v,typ=m=>m==="live"?"LIVE":"TEST";
function link(e,text){const a=el("a",0,text||"Open the evidence");a.href=e.link;a.target="_blank";return a}
function second(r){const p=el("p","second");p.append(el("b",0,"Learned second opinion: "),(r.second&&r.second.text)||"Not available.");return p}
function beep(){try{const a=new AudioContext(),o=a.createOscillator(),g=a.createGain();o.frequency.value=880;g.gain.value=.12;o.connect(g).connect(a.destination);o.start();o.stop(a.currentTime+.3);setTimeout(()=>a.close(),800)}catch{}}
function banner(){const b=$("banner");if(!alarms.length){b.hidden=true;return}const r=alarms[alarms.length-1];b.hidden=false;
$("bhead").textContent="High Risk: "+r.user+" · "+typ(r.mode)+" · "+r.time.slice(11)+" · risk "+r.score+" of 100";
$("bwhy").textContent=(r.evidence[0]?r.evidence[0].rule+": ":"")+r.text;$("bmore").textContent=alarms.length>1?"and "+(alarms.length-1)+" more":""}
$("dismiss").onclick=()=>{alarms=[];banner()};
$("sound").onclick=()=>{sound=!sound;$("sound").setAttribute("aria-pressed",sound);$("sound").textContent=sound?"Sound off":"Sound on";if(sound)beep()};
function details(r){const d=el("tr","detail"),c=el("td");c.colSpan=9;const dl=el("dl"),row=(k,...v)=>{dl.append(el("dt",0,k));const dd=el("dd");dd.append(...v);dl.append(dd)};
row("Result",r.verdict+(r.score?" · risk "+r.score+" of 100":""));
if(r.evidence.length)for(const e of r.evidence)row("Rule",el("p","ev",e.rule+" ("+e.level+")"),el("p","ev",e.text));else row("Reason",r.text);
row("Learned second opinion",(r.second&&r.second.text)||"Not available.");
row("Person",r.user);row("Login",r.success?"Succeeded":"Failed");row("Time",r.time+" company time (Asia/Kolkata), this laptop's clock");
row("Place",r.city+(r.place?" · "+r.place:""));row("IP address",r.ip||"Not given");row("Device",r.device||"Not given");
const code=el("code",0,r.original||"");row("Original record",code);
c.append(dl);const ls=el("div","links");for(const e of r.evidence)ls.append(link(e,"Open in Vizhi: "+e.rule));ls.append(el("span",0,"Vizhi event #"+r.id+" ("+typ(r.mode)+")"));c.append(ls);d.append(c);return d}
function toggle(r){open=open===r.key?null:r.key;changed=true;draw();const d=document.querySelector("tr.rec[aria-expanded=true]");
if(d)d.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"})}
function draw(){if(!changed)return;changed=false;const list=rows.filter(r=>mode==="all"||r.mode===mode),n=$("now"),r=list[list.length-1];n.className="card "+(r?cls(r.verdict):"");n.replaceChildren(el("p","meta",r?"Newest login · "+typ(r.mode):"Newest login"));
if(r){n.append(el("h1",0,r.verdict==="Normal"?(r.success?"Normal Login – No Threat Detected":"Wrong password – no attack pattern so far"):r.verdict+": "+r.user));
n.append(el("p","meta",[r.user,r.success?"signed in":"failed to sign in",r.city,r.time,r.device_name,r.score?"risk "+r.score+" of 100":""].filter(Boolean).join(" · ")));
if(r.evidence.length){const u=el("ul");for(const e of r.evidence){const li=el("li");li.append(el("strong",0,e.rule+" ("+e.level+"): "),e.text+" ",link(e));u.append(li)}n.append(u)}n.append(second(r))}
else n.append(el("h1",0,"Waiting for the first login"),el("p","meta","It will appear here by itself."));
const out=[];for(const r of list.slice(-200).reverse()){const t=el("tr","rec"),td=(...x)=>{const c=el("td");c.append(...x);t.append(c);return c};t.tabIndex=0;t.setAttribute("aria-expanded",open===r.key);
t.onclick=()=>toggle(r);t.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();toggle(r)}};
td(el("span","tag t"+r.mode,typ(r.mode)));const v=td(el("span","tag t"+cls(r.verdict),r.verdict));if(r.score)v.append(el("small",0,"Risk "+r.score));td(el("strong",0,r.user));td(el("span",r.success?"good":"bad",r.success?"Succeeded":"Failed"));
td(r.time.slice(0,10),el("small",0,r.time.slice(11))).classList.add("num");td(r.city,el("small",0,r.place));td(r.ip||"Not given");const sys=r.device_name&&r.device.startsWith(r.device_name+" · ")?r.device.slice(r.device_name.length+3):(r.device!==r.device_name?r.device:"");
td(r.device_name||r.device||"Not given",el("small",0,sys));
td(r.evidence.length?r.evidence.map(e=>e.rule).join(", "):r.text,el("small",0,r.evidence.length?r.text:""));out.push(t);if(open===r.key)out.push(details(r))}
const focused=document.activeElement&&document.activeElement.closest&&document.activeElement.closest("tr.rec");const fi=focused?[...$("rows").children].indexOf(focused):-1;
$("rows").replaceChildren(...out);if(fi>=0&&$("rows").children[fi])$("rows").children[fi].focus();
$("empty").hidden=list.length>0;const c=k=>list.filter(r=>r.verdict===k).length;$("count").textContent=list.length+" logins: "+c("High Risk")+" High Risk, "+c("Suspicious")+" Suspicious, "+c("Normal")+" Normal"}
document.querySelectorAll("[data-m]").forEach(b=>b.onclick=()=>{mode=b.dataset.m;document.querySelectorAll("[data-m]").forEach(x=>x.setAttribute("aria-pressed",x===b));changed=true;draw()});
async function tick(){try{const s=await(await fetch("state?since="+rows.length)).json();$("conn").textContent="● Watching";$("conn").className="good";$("url").textContent=s.url;
if(base===null)base=s.total;/* records saved before this page opened never raise the banner */
if(s.total<rows.length){rows=[];base=null}else if(s.rows.length){const start=rows.length;rows=rows.concat(s.rows);changed=true;
const fresh=s.rows.filter((r,i)=>start+i>=base&&r.verdict==="High Risk");if(fresh.length){alarms=alarms.concat(fresh);banner();if(sound)beep()}}
$("active").textContent="Active devices: "+s.devices.length;$("devs").replaceChildren(...s.devices.map(d=>el("li",0,d.name+" · "+d.system+" · "+(d.page==="live"?"Live login":"Test login"))));draw()}
catch{$("conn").textContent="Stopped. Start vizhi_live_v2.py again.";$("conn").className="bad"}setTimeout(tick,700)}tick();
</script></body></html>"""


def fill(page: str, **values: str) -> str:
    for name, value in {"CSS": CSS, "JS": SEND_JS, **values}.items():
        page = page.replace(f"__{name}__", value)
    return page


class Base(BaseHTTPRequestHandler):
    timeout = 30
    hub: Hub

    def reply(self, code: int, body: str, kind: str = "application/json",
              extra: tuple[tuple[str, str], ...] = ()) -> None:
        data = body.encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(data))),
                     ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


class Monitor(Base):
    """This laptop only."""

    url = ""

    def do_GET(self) -> None:
        if self.headers.get("Host") not in (f"127.0.0.1:{MONITOR_PORT}", f"localhost:{MONITOR_PORT}"):
            return self.reply(403, "{}")
        path = urllib.parse.urlsplit(self.path)
        if path.path == "/":
            return self.reply(200, fill(MONITOR_PAGE), "text/html")
        if path.path == "/state":
            try:
                since = max(0, int(urllib.parse.parse_qs(path.query).get("since", ["0"])[0]))
            except ValueError:
                since = 0
            rows = self.hub.rows
            return self.reply(200, json.dumps({"rows": rows[since:since + 2000], "total": len(rows),
                                               "url": self.url, "devices": self.hub.devices.active()}))
        self.reply(404, "{}")


class Login(Base):
    """Other laptops: two login pages, nothing else. No records can be read from here."""

    code = ""

    def peer(self) -> str:
        """The sender's network address (the per-address limit and the IP column)."""
        return self.client_address[0]

    def token(self) -> str | None:
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        return jar[COOKIE].value if COOKIE in jar else None

    def do_GET(self) -> None:
        if self.path == f"/{self.code}" or self.path == f"/{self.code}/":
            self.send_response(302)
            self.send_header("Location", f"/{self.code}/live")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        here = ' aria-current="page"'
        device = self.hub.devices.get(self.token())
        named = js_value(device["name"] if device else None)
        if self.path == f"/{self.code}/live":
            return self.reply(200, fill(LIVE_PAGE, TITLE="live login", WIDE="500", L=here, T="",
                                        DEVICE=named), "text/html")
        if self.path == f"/{self.code}/test":
            cities = "".join(f"<option>{c}</option>" for c in sorted(self.hub.known))
            cities = cities.replace("<option>Bengaluru<", "<option selected>Bengaluru<")
            people = "".join(f"<option>{p}</option>" for p in (
                "bala", "naveen", "manoj", "shalini", "lakshmi", "gokul", "janani", "mohan", "revathi"))
            return self.reply(200, fill(TEST_PAGE, TITLE="test login", WIDE="760", L="", T=here,
                                        CITIES=cities, PEOPLE=people, NOW=str(int(time.time() * 1000)),
                                        DEVICE=named), "text/html")
        self.reply(404, "Not found. Check the address on the main laptop.", "text/plain")

    def do_POST(self) -> None:
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = -1
        if not 0 < size <= 8192:
            self.close_connection = True
            return self.reply(413, '{"error":"That request is too large."}')
        body = self.rfile.read(size)
        what = {f"/{self.code}/api/{w}": w for w in ("live", "test", "device", "beat")}.get(self.path)
        origin = self.headers.get("Origin")
        if (what is None or self.headers.get("Content-Type") != "application/json"
                or origin != f"https://{self.headers.get('Host')}"):
            return self.reply(403, '{"error":"This page is out of date. Reload it."}')
        try:
            form = json.loads(body)
            if not isinstance(form, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, '{"error":"That request could not be read."}')
        token, agent = self.token(), self.headers.get("User-Agent", "")
        if what == "beat":  # small and frequent: not counted against the per-address limit
            heard = self.hub.devices.beat(token, "test" if form.get("page") == "test" else "live")
            return self.reply(200 if heard else 403, "{}")
        address = self.peer()
        if not self.hub.allow(address):
            return self.reply(429, '{"error":"Too many tries. Wait one minute."}')
        try:
            if what == "device":
                new = self.hub.devices.name(token, form.get("name"), device_name(agent))
                cookie = (f"{COOKIE}={new}; Path=/{self.code}; Max-Age=2592000; Secure; HttpOnly; "
                          "SameSite=Strict")
                return self.reply(200, '{"named":true}', extra=(("Set-Cookie", cookie),))
            device = self.hub.devices.get(token)
            if device is None:
                raise Problem("Name this device first. Reload the page.")
            row = (self.hub.live(form, address, agent, device) if what == "live" else self.hub.test(form))
        except Problem as e:
            return self.reply(200, json.dumps({"error": str(e)}))
        # The verdict stays on the main laptop: a login page must not tell an attacker.
        self.reply(200, json.dumps({"success": row["success"], "time": row["time"]}))


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128  # many devices at once: connections wait here instead of being refused

    def handle_error(self, request: object, client_address: object) -> None:
        if not isinstance(sys.exc_info()[1], (OSError, ssl.SSLError)):
            super().handle_error(request, client_address)


def my_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing; asks which network card would be used
            return s.getsockname()[0]
        except OSError:
            return ""


def certificate(data: Path, address: str) -> tuple[Path, Path]:
    """A home-made certificate: browsers only share a location with an https page."""
    cert, key, conf = data / "cert.pem", data / "key.pem", data / "cert.cnf"
    conf.write_text("[req]\nprompt=no\ndistinguished_name=n\nx509_extensions=e\n[n]\nCN=Vizhi practice\n"
                    f"[e]\nsubjectAltName=IP:{address},IP:127.0.0.1,DNS:localhost\n"
                    "basicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "7",
                    "-config", str(conf), "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    key.chmod(0o600)
    return cert, key


def busy(port: int) -> bool:
    """True if anything holds the port, including a program listening on every address (IPv6
    included), which a test connection to 127.0.0.1 would not notice."""
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # closed connections do not count
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def start_vizhi(data: Path, mode: str, port: int, command: list[str]) -> subprocess.Popen:
    env = {**os.environ, "VIZHI_DB": str(data / f"{mode}.db"), "VIZHI_PORT": str(port),
           "PYTHONPATH": str(REPO)}
    out = open(data / f"{mode}_server.log", "a", encoding="utf-8")
    return subprocess.Popen([sys.executable, *command], cwd=REPO, env=env, stdout=out, stderr=out)


def wait_ready(data: Path, mode: str, process: subprocess.Popen) -> None:
    for _ in range(240):
        if process.poll() is not None:
            break
        try:
            get(mode, "/api/imports")
            return
        except OSError:
            time.sleep(0.25)
    raise SystemExit(f"Vizhi ({mode}) did not start. Read {data / f'{mode}_server.log'}")


def more_open_files(most: int = 8192) -> None:
    """Each waiting device holds an open connection. A Terminal on macOS starts with a limit of
    256 open files, too few for hundreds of devices at once, so raise this program's own limit."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = most if hard == resource.RLIM_INFINITY else min(most, hard)
    if soft != resource.RLIM_INFINITY and soft < want:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
        except (ValueError, OSError):
            pass  # keep the old limit; very many devices at once may then have to retry


class LiveMode:
    """Both Vizhi servers, the login pages and the monitor. stop() stops all of them."""

    def __init__(self, data: Path, address: str, login: type[Login] = Login) -> None:
        self.data, self.address, self.login_class = data, address, login
        self.children: list[subprocess.Popen] = []
        self.servers: list[Server] = []

    def start(self) -> None:
        more_open_files()
        cert, key = certificate(self.data, self.address)
        code_file = self.data / "code.txt"
        if not code_file.exists():
            write_private(code_file, "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789")
                                             for _ in range(6)))
        self.children.append(start_vizhi(self.data, "live", LIVE_PORT, ["-m", "server.main"]))
        self.children.append(start_vizhi(self.data, "test", TEST_PORT, ["tools/demo.py"]))
        for mode, child in zip(("live", "test"), self.children, strict=True):
            wait_ready(self.data, mode, child)
        Base.hub = Hub(self.data)
        Login.code = code_file.read_text().strip()
        Monitor.url = f"https://{self.address}:{LOGIN_PORT}/{Login.code}"
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        login = Server(("0.0.0.0", LOGIN_PORT), self.login_class)
        # The handshake happens in each visitor's own thread, so one slow visitor blocks nobody.
        login.socket = context.wrap_socket(login.socket, server_side=True, do_handshake_on_connect=False)
        monitor = Server(("127.0.0.1", MONITOR_PORT), Monitor)
        for server in (login, monitor):
            self.servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()
        for child in self.children:
            child.terminate()
        for child in self.children:
            try:
                child.wait(8)
            except subprocess.TimeoutExpired:
                child.kill()


def fresh(data: Path) -> None:
    """Move the old logins aside; keep the accounts, device names and the page address."""
    if not data.exists():
        return
    old = data.with_name(f"{data.name}-old-{datetime.now(IST):%Y%m%d-%H%M%S}")
    data.rename(old)
    make_data(data)
    for name in KEPT_BY_FRESH:
        if (old / name).exists():
            shutil.copy2(old / name, data / name)
            os.chmod(data / name, 0o600)


def main() -> None:
    ask = argparse.ArgumentParser(description="Vizhi live v2: other laptops log in, this one watches.")
    ask.add_argument("--fresh", action="store_true", help="start with no logins; old ones, accounts "
                     "and device names are kept")
    ask.add_argument("--ip", help="this laptop's address on the shared network, if the guess is wrong")
    ask.add_argument("--add-user", metavar="NAME", help="make a practice account; its password is shown once")
    ask.add_argument("--list-users", action="store_true", help="show the practice account names")
    ask.add_argument("--remove-user", metavar="NAME", help="remove a practice account")
    ask.add_argument("--data", type=Path, default=DEFAULT_DATA, help="the data folder (for tests)")
    opt = ask.parse_args()
    data: Path = opt.data.resolve()
    if opt.add_user or opt.list_users or opt.remove_user:
        make_data(data)
        accounts = Accounts(data / "accounts.json")
        try:
            if opt.add_user:
                password = accounts.add(opt.add_user)
                print(f"Account made for {opt.add_user.strip()}.\nPractice password: {password}\n"
                      "It is shown only this once and is not saved anywhere: write it down now.")
            elif opt.remove_user:
                print(f"Removed {opt.remove_user.strip()}." if accounts.remove(opt.remove_user)
                      else f"There is no account named {opt.remove_user.strip()}.")
            else:
                names = accounts.names()
                print("\n".join(names) if names else "No accounts yet. Add one: --add-user NAME")
        except Problem as e:
            raise SystemExit(str(e)) from None
        return
    if not (REPO / "server" / "main.py").exists():
        raise SystemExit("Put vizhi_live_v2.py inside the Vizhi folder (the one with Makefile), then start it there.")
    if not (REPO / "web" / "dist" / "index.html").exists():
        raise SystemExit("The Vizhi pages are not built yet. Run: make build")
    taken = [str(p) for p in (LIVE_PORT, TEST_PORT, MONITOR_PORT, LOGIN_PORT) if busy(p)]
    if taken:
        raise SystemExit(f"Port {', '.join(taken)} is already in use. Stop the other Vizhi first (Ctrl+C in its window).")
    address = opt.ip or my_address()
    if not address or address.startswith("127."):
        raise SystemExit("This laptop is not on a network. Join the Wi-Fi or hotspot, then start again.")
    if opt.fresh:
        fresh(data)
    make_data(data)
    mode = LiveMode(data, address)

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):  # closing the window also stops both Vizhi servers
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    try:
        print("Starting Vizhi (about 10 seconds)…", flush=True)
        mode.start()
        names = Base.hub.accounts.names()
        who = ", ".join(names) if names else "none yet: add one with --add-user NAME"
        print(f"\nReady.\n  This laptop:    http://127.0.0.1:{MONITOR_PORT}   (Login Records)\n"
              f"  Other laptops:  {Monitor.url}\n  Accounts:       {who}\n\n"
              "Keep this window open. Ctrl+C stops everything.", flush=True)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopped. The logins are saved.")
    finally:
        mode.stop()


if __name__ == "__main__":
    main()
