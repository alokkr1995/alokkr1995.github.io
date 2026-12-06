#!/usr/bin/env python3
"""Append one follower reading to viralens/hourly.json (used by the app's follower candles).
Usage: python3 hourly_snap.py <instagram followers or -> <youtube subscribers or ->
Follower counts are public numbers, so this file is plain JSON. Keeps the last 120 days."""
import json, os, sys
from datetime import datetime, timedelta, timezone
IST = timezone(timedelta(hours=5, minutes=30))
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hourly.json")
d = json.load(open(path)) if os.path.exists(path) else {"snaps": []}
now = datetime.now(IST)
row = {"t": now.isoformat(timespec="seconds")}
for name, v in (("instagram", sys.argv[1] if len(sys.argv) > 1 else "-"), ("youtube", sys.argv[2] if len(sys.argv) > 2 else "-")):
    v = v.replace(",", "").strip()
    if v.isdigit():
        row[name] = int(v)
if len(row) == 1:
    sys.exit("no numbers given")
last = d["snaps"][-1] if d["snaps"] else None
# sanity: a jump of more than 20% in an hour is a misread, not followers
for k in ("instagram", "youtube"):
    if last and k in row and last.get(k) and abs(row[k] - last[k]) > max(50, last[k] * 0.2):
        print(f"WARN: {k} {last[k]} -> {row[k]} looks wrong, dropped"); row.pop(k)
if len(row) == 1:
    sys.exit("nothing usable")
cut = (now - timedelta(days=120)).isoformat()
d["snaps"] = [x for x in d["snaps"] if x["t"] >= cut] + [row]
d["updated"] = row["t"]
json.dump(d, open(path, "w"), separators=(",", ":"))
print("ok", row, len(d["snaps"]))
