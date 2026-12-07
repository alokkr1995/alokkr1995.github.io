#!/usr/bin/env python3
"""Turn what the free refresh read straight from Instagram (insights pages) and YouTube Studio into the raw files
build_data.py expects — no vidIQ, no credits.

usage: VANTAGE_KEY=... python3 direct_to_raw.py <direct_dir> <raw_dir> <site_viralens_dir>

<direct_dir> holds what the browser read (see DIRECT_REFRESH.md):
  ig_grid.json      [{"sc","reel","thumb","alt"}]                 every post on the profile grid
  ig_insights.json  [{"sc","views","viewers","likes","comments","saves","shares","engaged","follows"}]   per post (media id)
  ig_account.json   {"followers","views30","viewers30","interactions30","engaged30","profileVisits30","linkTaps30"}
  yt_studio.json    [{"id","title","vis","date","views","comments","dur","type"}]   YouTube Studio content rows
  yt_channel.json   {"subscribers"}
"""
import base64, json, os, re, sys, zlib
from datetime import datetime, timedelta, timezone
IST = timezone(timedelta(hours=5, minutes=30))
D, RAW, APP = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(RAW, exist_ok=True)
A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
def mid(sc):
    n = 0
    for c in sc:
        n = n * 64 + A.index(c)
    return n
def rj(n, d=None):
    p = os.path.join(D, n)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else d
def wj(n, o):
    json.dump(o, open(os.path.join(RAW, n), "w", encoding="utf-8"), ensure_ascii=False)

# previous build (for exact YouTube times and likes that Studio's list doesn't show)
prev = {}
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    kdf = json.load(open(os.path.join(APP, "tools", "kdf.json")))
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(kdf["salt"]), iterations=kdf["iter"]).derive(os.environ["VANTAGE_KEY"].encode())
    b = json.load(open(os.path.join(APP, "data.enc.json")))
    prev = json.loads(zlib.decompress(AESGCM(key).decrypt(base64.b64decode(b["iv"]), base64.b64decode(b["ct"]), None)))
except Exception as e:
    print("WARN previous data:", e)
old_yt = {v.get("id"): v for pc in prev.get("pieces", []) for pl, v in (pc.get("platforms") or {}).items() if pl == "youtube"}
old_ig = {v.get("id"): pc for pc in prev.get("pieces", []) for pl, v in (pc.get("platforms") or {}).items() if pl == "instagram"}

# ---------- Instagram ----------
grid = rj("ig_grid.json", []) or []
ins = {x.get("sc"): x for x in (rj("ig_insights.json", []) or []) if x.get("views") is not None}
acc = rj("ig_account.json", {}) or {}
posts, cut = [], datetime.now(IST) - timedelta(days=30)
tot = dict(likes=0, comments=0, shares=0, saves=0)
for g in grid:
    i = mid(g["sc"]); m = ins.get(g["sc"])
    ts = datetime.fromtimestamp(((i >> 23) + 1314220021721) / 1000, IST)
    if not m:
        # not read this run: keep the numbers from the last build
        opc = old_ig.get(g["sc"])
        ov = ((opc or {}).get("platforms") or {}).get("instagram")
        if not ov:
            continue
        m = {"views": ov.get("views"), "viewers": ov.get("reach"), "likes": ov.get("likes"), "comments": ov.get("comments"),
             "shares": ov.get("shares"), "saves": ov.get("saves"), "follows": ov.get("follows")}
    vals = {"views": m.get("views"), "reach": m.get("viewers"), "likes": m.get("likes"), "comments": m.get("comments"),
            "shares": m.get("shares"), "saved": m.get("saves"), "follows": m.get("follows"), "viewers": m.get("viewers")}
    posts.append({"id": str(i), "media_product_type": "REELS" if g.get("reel") else "FEED",
                  "permalink": f"https://www.instagram.com/{'reel' if g.get('reel') else 'p'}/{g['sc']}/",
                  "timestamp": ts.isoformat(), "caption": g.get("alt") or (old_ig.get(g["sc"]) or {}).get("title") or "", "thumbnail_url": g.get("thumb") or f"https://www.instagram.com/p/{g['sc']}/media/?size=m",
                  "insights": {"data": [{"name": k, "values": [{"value": v or 0}]} for k, v in vals.items()]}})
    if ts >= cut:
        for k, f in (("likes", "likes"), ("comments", "comments"), ("shares", "shares"), ("saves", "saves")):
            tot[k] += m.get(f) or 0
wj("ig_posts.json", {"posts": posts})
def gained30(now_f):
    """net Instagram followers gained in the last 30 days, from our own follower readings"""
    try:
        snaps = json.load(open(os.path.join(APP, "tools", "history.json")))["snapshots"]
    except Exception:
        return 0
    cut = (datetime.now(IST) - timedelta(days=30)).isoformat()
    vals = [(s["t"], (s.get("f") or {}).get("instagram")) for s in snaps if (s.get("f") or {}).get("instagram") is not None]
    before = [v for t, v in vals if t <= cut]
    base = before[-1] if before else (vals[0][1] if vals else now_f)
    return max(0, now_f - base)

if acc.get("followers"):
    wj("ig_account.json", {"latest": {"followers": acc["followers"], "following": 0, "postCount": len(grid)},
                           "totals": {"views": acc.get("views30") or 0, "reach": acc.get("viewers30") or 0, **tot,
                                      "followersGained": gained30(acc["followers"]), "followersLost": 0,
                                      "profileVisits": acc.get("profileVisits30"), "linkTaps": acc.get("linkTaps30"),
                                      "interactions": acc.get("interactions30"), "engaged": acc.get("engaged30")},
                           "trend": []})
print("instagram:", len(grid), "on grid,", len(posts), "with insights, followers", acc.get("followers"))

# ---------- YouTube ----------
rows = rj("yt_studio.json", []) or []
ch = rj("yt_channel.json", {}) or {}
vids, views_all = [], 0
for r in rows:
    if (r.get("vis") or "").lower() != "public":
        continue
    v = old_yt.get(r["id"], {})
    when = v.get("date")
    if not when:
        try:
            when = datetime.strptime(r["date"].strip(), "%b %d, %Y").replace(hour=12, tzinfo=IST).isoformat()
        except Exception:
            when = datetime.now(IST).isoformat()
    views = int(r.get("views") or 0); views_all += views
    if (r.get("type") or "short") == "short":
        vids.append([r["id"], when, views, v.get("likes") or 0, int(r.get("comments") or 0), r.get("title") or ""])
yt = {"channel": {"id": "UCBddLQKZRyENLTDNj4N6Taw", "title": "The Katha Lok", "handle": "@the_kathalok",
                  "subscribers": ch.get("subscribers"), "views": views_all, "videos": len([r for r in rows if (r.get("vis") or '').lower() == 'public'])},
      "videos": vids}
if rows and ch.get("subscribers") is not None:
    wj("yt.json", yt)
print("youtube:", len(rows), "rows,", len(vids), "public shorts, subs", ch.get("subscribers"))
