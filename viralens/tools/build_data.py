#!/usr/bin/env python3
"""Viralens data builder.

python3 build_data.py RAW_DIR SITE_APP_DIR
  env VANTAGE_KEY = passphrase used to encrypt the app data (required)

RAW_DIR (any missing file is skipped):
  ig_account.json   {"latest":{followers,following,postCount},"totals":{...},"trend":[[date,reach,followersGained],...]}
  ig_posts.json     raw vidiq_instagram_my_post_analytics (mediaType=all) result  -> lifetime views/likes/... per post
  ig_reels.json     raw vidiq_instagram_my_post_analytics (default reels) result   -> watch %, skip rate, duration
  yt.json           {"channel":{...},"videos":[[id,publishedAt,views,likes,comments,title],...]}
  earnings.json     {"entries":[{"date","platform","amount","source","note"}]}
  yt_daily.json     {"rows":[[day,views,subsGained,subsLost,minutesWatched,likes,comments],...],"split":{"shorts":[views,minutes],"long":[views,minutes]},"long":[[id,date,views,likes,comments,title],...]}
  comments.json     {"youtube":[vidiq_video_comments threads],"instagram":{"<shortcode>":"<vidiq_instagram_comment_list text>"}}
  brands.json       {"items":[{"from","subject","date","snippet","url"}]}   (Gmail, brand / collab mail only)
  mails.json        {"items":[{"from","subject","date","snippet","url","platform","kind"}]}   (Gmail, mail from Instagram/YouTube/Meta)
  ads.json          {"connected":bool,"spent","impressions","reach","clicks","campaigns":[...]}
  ig_split.json     raw vidiq_instagram_my_account_analytics native report (metrics views,reach,total_interactions,shares,
                    replies,likes,comments,saves; breakdown media_product_type; total_value; last_30_days) -> stories vs reels vs ads
  yt_videos.json    {"rows":[[videoId,views,minutesWatched,avgViewSec,avgViewPct,subsGained,likes,comments],...]}  (YouTube Analytics, dimension video)
  yt_library.json   {"videos":[vidiq_user_videos items: all long videos (any privacy) + every private/unlisted/scheduled video]}
  (yt_daily/comments/brands/ads/yt_library are cached in tools/extras.enc.json, so a run may skip them)
  post_log.csv      (local only) Kathalok post log: reel ids + links per platform
  scripts.json      (local only) [{"key","date","src","mtime","text"}] script candidates from E:
  hourly_performance.csv (local only, used once to seed history)

SITE_APP_DIR/tools keeps state between runs: kdf.json (salt), catalog.enc.json (ids + scripts, encrypted),
history.json (view snapshots). Output: SITE_APP_DIR/data.enc.json
"""
import base64, csv, json, os, re, sys, zlib, statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

IST = timezone(timedelta(hours=5, minutes=30))
RAW, APP = sys.argv[1], sys.argv[2]
TOOLS = os.path.join(APP, "tools")
os.makedirs(TOOLS, exist_ok=True)
PASS = os.environ.get("VANTAGE_KEY")
if not PASS:
    sys.exit("VANTAGE_KEY not set")
NOW = datetime.now(IST)

def rj(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def wj(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

# ---------------- crypto ----------------
kdf_path = os.path.join(TOOLS, "kdf.json")
kdf = rj(kdf_path)
if not kdf:
    kdf = {"salt": base64.b64encode(os.urandom(16)).decode(), "iter": 250000}
    wj(kdf_path, kdf)
KEY = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(kdf["salt"]),
                 iterations=kdf["iter"]).derive(PASS.encode())

def enc(obj):
    iv = os.urandom(12)
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    ct = AESGCM(KEY).encrypt(iv, zlib.compress(raw, 9), None)
    return {"v": 1, "salt": kdf["salt"], "iter": kdf["iter"], "iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(ct).decode()}

def dec(blob):
    pt = AESGCM(KEY).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]), None)
    return json.loads(zlib.decompress(pt))

# the previous build: used to carry forward numbers this run could not read (watch %, skip rate, daily trend)
PREV = {}
try:
    if os.path.exists(os.path.join(APP, "data.enc.json")):
        PREV = dec(rj(os.path.join(APP, "data.enc.json")))
except Exception as e:
    print("WARN: previous data not readable:", e)

def ist(ts):
    ts = ts.replace("+0000", "+00:00").replace("Z", "+00:00")
    ts = re.sub(r"\.\d+(?=[+-]\d\d:\d\d$)", "", ts)
    return datetime.fromisoformat(ts).astimezone(IST)

# ---------------- series / text helpers ----------------
SERIES = [
    ("Shakuni", r"शकुनि|shakuni"),
    ("Parth Suno", r"पार्थ|krishna to arjun|what if i fail|what left was never|forest robber|sudama|five-year-old|dhruva|three generations|bhagiratha|oppenheimer|stands for you|stop getting up"),
    ("Divya Darshan", r"दिव्य दर्शन|divya darshan|curved trunk|serene in form|swift as the mind|son of vasudeva|god of love|नारायण|vakratunda|shantakaram"),
    ("Kurukshetra", r"कुरुक्षेत्र|kurukshetra|abhimanyu|अभिमन्यु|jayadrath|घटोत्कच|krishna vowed|गीता का जन्म|swayamvar|draupadi turned"),
    ("Hanuman", r"हनुमान|hanuman"),
    ("Karna", r"कर्ण|karna"),
    ("Ravan", r"रावण|ravana|ravan"),
    ("Dashavatar", r"दशावतार|कूर्म|avatar"),
    ("Ram", r"राम|\bram\b|rama|ahalya|dasharatha"),
    ("Krishna", r"कृष्ण|krishna|कान्हा|यशोदा|kamsa|कंस|kanha|putana|पूतना"),
]
PREFIX_SERIES = {"SK": "Shakuni", "PS": "Parth Suno", "DD": "Divya Darshan", "KU": "Kurukshetra", "HN": "Hanuman",
                 "KR": "Karna", "RV": "Ravan", "DA": "Dashavatar", "RM": "Ram", "KS": "Krishna", "VS": "Vishnu",
                 "AK": "Ansuni Katha", "WI": "Agar Aisa Hota"}

def series_of(text, rid=None):
    if rid:
        p = re.match(r"[A-Z]+", rid)
        if p and p.group(0) in PREFIX_SERIES:
            return PREFIX_SERIES[p.group(0)]
    t = (text or "").lower()
    for name, pat in SERIES:
        if re.search(pat, t, re.I):
            return name
    return "Other"

def fmt_of(series):
    return {"Parth Suno": "Motivation", "Divya Darshan": "Devotional"}.get(series, "Story series")

def clean_title(s):
    s = (s or "").strip().split("\n")[0]
    s = re.sub(r"#\S+", "", s).strip()
    return (s[:120] + "…") if len(s) > 120 else s

STOP = set("""के का की है हैं और में को ने से ये यह वो वह था थी थे तो पर एक भी नहीं कर लो दो हो हुआ हुई गया गई गए
जो जब तब कि क्या कैसे क्यों अब बस सब उस उन इस इन अपने अपनी अपना ही तक साथ लिए फिर रील सेव बताता हूँ कमेंट करो
the a an of to and in is was for on with his her he she it that this be as by at from who what why how""".split())

def toks(s):
    return {w for w in re.findall(r"[\u0900-\u097F]+|[a-zA-Z]+", (s or "").lower()) if len(w) > 1 and w not in STOP}

def norm_id(rid):
    if not rid:
        return None
    m = re.match(r"([A-Z]+)-?0*(\d+)", rid.upper())
    return m.group(1) + m.group(2) if m else rid.upper()

# ---------------- catalog (ids, links, scripts) ----------------
cat_path = os.path.join(TOOLS, "catalog.enc.json")
catalog = {"map": {}, "links": {}, "titles": {}, "scripts": {}}
if os.path.exists(cat_path):
    try:
        catalog = dec(rj(cat_path))
    except Exception as e:
        print("WARN: could not decrypt catalog:", e)

pl_path = os.path.join(RAW, "post_log.csv")
if os.path.exists(pl_path):
    with open(pl_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rid = (row.get("reel_id") or "").strip()
            if not rid or rid.startswith("FB-"):
                continue
            ig = re.search(r"instagram\.com/(?:reel|p)/([\w-]+)", row.get("instagram") or "")
            yt = re.search(r"(?:shorts/|v=|youtu\.be/)([\w-]{11})", row.get("youtube") or "")
            fb = re.search(r"https?://\S*facebook\.com/[^\s)]+", row.get("facebook") or "")
            if ig: catalog["map"]["ig:" + ig.group(1)] = rid
            if yt: catalog["map"]["yt:" + yt.group(1)] = rid
            L = catalog["links"].setdefault(rid, {})
            if fb: L["facebook"] = fb.group(0)
            catalog["titles"][rid] = {"title": row.get("title", ""), "type": row.get("type", ""),
                                      "date": row.get("date", ""), "slot": row.get("scheduled_ist", "")}

# ---------------- collect posts ----------------
posts = {}  # key "ig:SC" / "yt:ID"

igp = rj(os.path.join(RAW, "ig_posts.json"), {}) or {}
for p in igp.get("posts", []):
    m = {}
    for x in (p.get("insights") or {}).get("data", []):
        try: m[x["name"]] = x["values"][0]["value"]
        except Exception: pass
    sc = re.search(r"/(?:reel|p)/([\w-]+)", p.get("permalink", ""))
    sc = sc.group(1) if sc else p["id"]
    posts["ig:" + sc] = {
        "platform": "instagram", "id": sc, "date": ist(p["timestamp"]).isoformat(),
        "caption": p.get("caption", ""), "title": clean_title(p.get("caption", "")),
        "views": m.get("views", 0) or 0, "reach": m.get("reach", 0) or 0, "likes": m.get("likes", 0) or 0,
        "comments": m.get("comments", 0) or 0, "shares": m.get("shares", 0) or 0, "saves": m.get("saved", 0) or 0,
        "url": p.get("permalink"), "thumb": p.get("thumbnail_url") or p.get("media_url"),
        "follows": m.get("follows"), "viewers": m.get("viewers"),
    }
igr = rj(os.path.join(RAW, "ig_reels.json"), {}) or {}
for r in igr.get("reels", []):
    k = "ig:" + r.get("shortcode", "")
    b = posts.get(k)
    if b is None:
        b = posts[k] = {"platform": "instagram", "id": r["shortcode"], "date": ist(r["postedAt"]).isoformat(),
                        "caption": r.get("captionPreview", ""), "title": clean_title(r.get("captionPreview", "")),
                        "views": r.get("views", 0), "reach": 0, "likes": r.get("likes", 0), "comments": r.get("comments", 0),
                        "shares": r.get("shares", 0), "saves": r.get("saves", 0), "url": r.get("permalink"), "thumb": None}
    else:
        for f in ("views", "likes", "comments", "shares", "saves"):
            if (r.get(f) or 0) > (b.get(f) or 0):
                b[f] = r[f]
    b["duration"] = r.get("durationSeconds")
    b["watchedPct"] = round(r["avgWatchedPct"], 1) if r.get("avgWatchedPct") is not None else None
    b["skipRate"] = r.get("skipRate")
    b["avgWatchS"] = round(r["avgWatchTimeMs"] / 1000, 1) if r.get("avgWatchTimeMs") else None
    if r.get("thumbnailUrl"):
        b["thumb"] = r["thumbnailUrl"]

if PREV:
    # numbers a source can't give (watch % / skip rate on Instagram's API and pages): keep the last known values
    old = {v.get("id"): (pc, v) for pc in PREV.get("pieces", []) for pl, v in (pc.get("platforms") or {}).items() if pl == "instagram"}
    for k, b in posts.items():
        if b["platform"] != "instagram" or b["id"] not in old:
            continue
        opc, ov = old[b["id"]]
        for f in ("watchedPct", "skipRate", "duration", "avgWatchS"):
            if b.get(f) is None:
                b[f] = ov.get(f) if ov.get(f) is not None else opc.get(f)

yt = rj(os.path.join(RAW, "yt.json"), {}) or {}
for vid, ts, views, likes, comments, title in yt.get("videos", []):
    posts["yt:" + vid] = {"platform": "youtube", "id": vid, "date": ist(ts).isoformat(), "caption": title,
                          "title": clean_title(title), "views": views, "likes": likes, "comments": comments,
                          "shares": 0, "saves": 0, "url": f"https://www.youtube.com/shorts/{vid}",
                          "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}

# ---------------- scripts ----------------
cands = rj(os.path.join(RAW, "scripts.json"), []) or []
for c in cands:
    c["tok"] = toks(c["text"][:700])
    c["nkey"] = norm_id(c["key"])

def match_script(rid, text, date):
    if not cands:
        return None
    d = datetime.fromisoformat(date).date()
    best, bs = None, 0.0
    pt = toks(text)
    nid = norm_id(rid) if rid else None
    for c in cands:
        if not re.match(r"\d{4}-\d\d-\d\d", c.get("date") or ""):
            continue
        cd = datetime.fromisoformat(c["date"]).date()
        if not (-6 <= (d - cd).days <= 2):
            continue
        ov = len(pt & c["tok"]) / max(len(pt), 1) if pt else 0
        score = ov + (0.5 if nid and c["nkey"] == nid else 0) + c["mtime"] / 1e13
        if score > bs:
            best, bs = c, score
    if best and (bs >= 0.62 or (bs >= 0.33 and not nid)):
        return {"text": best["text"], "src": best["src"]}
    return None

# ---------------- pieces (one story across platforms) ----------------
pieces = {}
for k, p in sorted(posts.items(), key=lambda kv: kv[1]["date"]):
    rid = catalog["map"].get(k)
    pid = rid or k.replace(":", "-")
    pc = pieces.setdefault(pid, {"id": pid, "reelId": rid, "platforms": {}, "date": p["date"]})
    pc["platforms"][p["platform"]] = {f: p.get(f) for f in ("id", "url", "views", "likes", "comments", "shares", "saves",
                                                                 "reach", "watchedPct", "skipRate", "duration", "avgWatchS", "date", "follows")}
    if p["platform"] == "instagram" or "title" not in pc:
        pc["title"] = p["title"]; pc["caption"] = p["caption"]
    if p.get("thumb") and (p["platform"] == "instagram" or not pc.get("thumb")):
        pc["thumb"] = p["thumb"]
    pc["date"] = min(pc["date"], p["date"])

def _ser(pc):
    return series_of(pc.get("caption", "") + " " + (catalog["titles"].get(pc["reelId"], {}).get("title", "") if pc["reelId"] else ""), pc["reelId"])
singles = [pc for pc in pieces.values() if len(pc["platforms"]) == 1]
for pc in sorted(singles, key=lambda x: x["date"]):
    if pc["id"] not in pieces or len(pc["platforms"]) != 1:
        continue
    mine = next(iter(pc["platforms"])); other = "youtube" if mine == "instagram" else "instagram"
    best, bd = None, None
    for q in pieces.values():
        if q is pc or other not in q["platforms"] or mine in q["platforms"] or _ser(q) != _ser(pc):
            continue
        dd = abs((datetime.fromisoformat(q["date"]) - datetime.fromisoformat(pc["date"])).total_seconds()) / 3600
        if dd <= 18 and (bd is None or dd < bd):
            best, bd = q, dd
    if best:
        keep, drop = (best, pc) if best["reelId"] or not pc["reelId"] else (pc, best)
        keep["platforms"].update(drop["platforms"])
        if "instagram" in drop["platforms"]:
            keep["title"], keep["caption"] = drop["title"], drop["caption"]
            keep["thumb"] = drop.get("thumb") or keep.get("thumb")
        keep["date"] = min(keep["date"], drop["date"])
        del pieces[drop["id"]]

for pid, pc in pieces.items():
    rid = pc["reelId"]
    meta_t = catalog["titles"].get(rid, {}).get("title", "") if rid else ""
    pc["series"] = series_of(pc.get("caption", "") + " " + meta_t, rid)
    pc["format"] = fmt_of(pc["series"])
    if rid and catalog["links"].get(rid, {}).get("facebook"):
        pc["platforms"]["facebook"] = {"url": catalog["links"][rid]["facebook"], "views": None}
    for f in ("views", "likes", "comments", "shares", "saves"):
        pc[f] = sum((v.get(f) or 0) for v in pc["platforms"].values())
    fl = [v.get("follows") for v in pc["platforms"].values() if v.get("follows") is not None]
    pc["follows"] = sum(fl) if fl else None
    ig = pc["platforms"].get("instagram", {})
    pc["watchedPct"], pc["skipRate"], pc["duration"] = ig.get("watchedPct"), ig.get("skipRate"), ig.get("duration")
    pc["hour"] = datetime.fromisoformat(pc["date"]).hour
    pc["ageH"] = round((NOW - datetime.fromisoformat(pc["date"])).total_seconds() / 3600, 1)
    if pid not in catalog["scripts"]:
        m = match_script(rid, pc.get("caption", ""), pc["date"])
        if m:
            catalog["scripts"][pid] = m
    pc["hasScript"] = pid in catalog["scripts"]
    pc.pop("caption", None)

# ---------------- verdicts & reasons ----------------
P = list(pieces.values())
mature = [p for p in P if p["ageH"] >= 24]
def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None
base = {
    "views": med([p["views"] for p in mature]) or 1,
    "skip": med([p["skipRate"] for p in P]),
    "watched": med([p["watchedPct"] for p in P]),
    "sharesK": med([p["shares"] / p["views"] * 1000 for p in mature if p["views"] > 50]),
    "savesK": med([p["saves"] / p["views"] * 1000 for p in mature if p["views"] > 50]),
    "commentsK": med([p["comments"] / p["views"] * 1000 for p in mature if p["views"] > 50]),
}
hour_v = defaultdict(list)
for p in mature:
    hour_v[p["hour"]].append(p["views"])
hour_med = {h: statistics.median(v) for h, v in hour_v.items() if len(v) >= 3}

def r1(x): return round(x, 1)
for p in P:
    ratio = p["views"] / base["views"]
    early = p["ageH"] < 24
    v = "early" if early else "viral" if ratio >= 3 else "strong" if ratio >= 1.4 else "average" if ratio >= 0.7 else "weak"
    p["verdict"], p["vsMedian"] = v, round(ratio, 2)
    why = []
    if p["skipRate"] is not None and base["skip"]:
        d = p["skipRate"] - base["skip"]
        if d >= 4: why.append(("-", f"Weak hook — {r1(p['skipRate'])}% swiped away in the first seconds (your usual is {r1(base['skip'])}%). The opening line or image didn't stop the scroll."))
        elif d <= -4: why.append(("+", f"Strong hook — only {r1(p['skipRate'])}% swiped away (your usual is {r1(base['skip'])}%)."))
    if p["watchedPct"] is not None and base["watched"]:
        d = p["watchedPct"] - base["watched"]
        dur = f" of a {p['duration']}s reel" if p.get("duration") else ""
        if d <= -4: why.append(("-", f"People left early — watched {r1(p['watchedPct'])}%{dur} (usual {r1(base['watched'])}%). The middle loses them; raise the stakes sooner."))
        elif d >= 4: why.append(("+", f"Held attention — watched {r1(p['watchedPct'])}%{dur} (usual {r1(base['watched'])}%)."))
    if p["duration"] and p["duration"] >= 110 and (p["watchedPct"] or 100) < (base["watched"] or 0):
        why.append(("-", f"Long for a reel ({p['duration']}s) — completion suffers."))
    if p["views"] > 150 and base["sharesK"]:
        sk = p["shares"] / p["views"] * 1000
        if sk >= base["sharesK"] * 2 and p["shares"] >= 10: why.append(("+", f"Very shareable — {p['shares']:,} shares ({r1(sk)} per 1K views; usual {r1(base['sharesK'])})."))
        elif sk <= base["sharesK"] * 0.4: why.append(("-", f"Few shares ({p['shares']}) — nothing made people send it on."))
    if p["views"] > 150 and base["savesK"]:
        sv = p["saves"] / p["views"] * 1000
        if sv >= base["savesK"] * 2 and p["saves"] >= 10: why.append(("+", f"Saved a lot — {p['saves']:,} saves."))
    if p["views"] > 300 and base["commentsK"] is not None:
        ck = p["comments"] / p["views"] * 1000
        if p["comments"] == 0: why.append(("-", "Zero comments — the call-to-action didn't land."))
        elif ck >= max(base["commentsK"] * 2, 1) and p["comments"] >= 5: why.append(("+", f"Comment magnet — {p['comments']:,} comments."))
    hm = hour_med.get(p["hour"])
    if hm is not None:
        if hm < base["views"] * 0.75: why.append(("-", f"Posted at {p['hour']:02d}:00 — one of your weaker slots (typical {int(hm):,} views there)."))
        elif hm > base["views"] * 1.3: why.append(("+", f"Posted at {p['hour']:02d}:00 — one of your best slots."))
    if early:
        why.insert(0, ("~", f"Only {p['ageH']:.0f}h old — the final verdict comes after 24 hours."))
    lead = {"viral": "+", "strong": "+", "average": "~", "weak": "-", "early": "~"}[v]
    why.sort(key=lambda w: 0 if w[0] == lead else 1)
    p["why"] = [{"s": s, "t": t} for s, t in why[:5]]

# ---------------- history (snapshots) & today ----------------
hist_path = os.path.join(TOOLS, "history.json")
hist = rj(hist_path, {"snapshots": []})
hp = os.path.join(RAW, "hourly_performance.csv")
if not hist["snapshots"] and os.path.exists(hp):
    by_run = defaultdict(dict)
    with open(hp, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                t = datetime.strptime(row["run_time_ist"], "%Y-%m-%d %H:%M").replace(tzinfo=IST).isoformat()
                by_run[t]["ig:" + row["shortcode"]] = int(float(row["views"]))
            except Exception:
                pass
    for t in sorted(by_run):
        hist["snapshots"].append({"t": t, "v": by_run[t], "seed": True})

ig_acc = rj(os.path.join(RAW, "ig_account.json"), {}) or {}
ch = yt.get("channel", {})
hist["snapshots"].append({"t": NOW.isoformat(), "v": {k: p["views"] for k, p in posts.items()},
                          "f": {"instagram": ig_acc.get("latest", {}).get("followers"), "youtube": ch.get("subscribers")}})
cut = (NOW - timedelta(days=45)).isoformat()
hist["snapshots"] = sorted([s for s in hist["snapshots"] if s["t"] >= cut], key=lambda s: s["t"])
# the PC backend builds every few minutes: keep every reading from the last 2 days, older ones one per hour
recent = (NOW - timedelta(days=2)).isoformat()
_kept, _hours = [], set()
for s in hist["snapshots"]:
    if s["t"] >= recent or s.get("seed"):
        _kept.append(s); continue
    h = s["t"][:13]
    if h not in _hours:
        _hours.add(h); _kept.append(s)
hist["snapshots"] = _kept
wj(hist_path, hist)

midnight = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
def view_at(key, before_iso, max_age_h=8):
    """views of a post at a moment, from the latest snapshot at/before it — only if that snapshot is recent enough."""
    val, when = None, None
    for s in hist["snapshots"]:
        if s["t"] <= before_iso and key in s["v"]:
            val, when = s["v"][key], s["t"]
    if when is None:
        return None
    age = (datetime.fromisoformat(before_iso) - datetime.fromisoformat(when)).total_seconds() / 3600
    return val if age <= max_age_h else None

def gain(key, p, t0, t1=None):
    """views a post gained between t0 and t1 (now if None); None if unknown."""
    end = p["views"] if t1 is None else view_at(key, t1.isoformat())
    if end is None: return None
    if t1 is not None and p["date"] >= t1.isoformat(): return 0
    start = 0 if p["date"] >= t0.isoformat() else view_at(key, t0.isoformat())
    if start is None: return None
    return max(0, end - start)

today_g, today_per = defaultdict(int), {}
for k, p in posts.items():
    g = gain(k, p, midnight)
    if g is not None:
        today_g[p["platform"]] += g; today_per[k] = g
for pc in P:
    ks = [("ig:" if pl == "instagram" else "yt:") + str(v.get("id")) for pl, v in pc["platforms"].items() if pl in ("instagram", "youtube")]
    known = [today_per[k] for k in ks if k in today_per]
    pc["today"] = sum(known) if known else None
    for pl, v in pc["platforms"].items():
        if pl in ("instagram", "youtube"):
            kk = ("ig:" if pl == "instagram" else "yt:") + str(v.get("id"))
            v["today"] = today_per.get(kk)

daily = []
for i in range(13, -1, -1):
    d0 = midnight - timedelta(days=i); d1 = None if i == 0 else d0 + timedelta(days=1)
    tot, known = defaultdict(int), False
    for k, p in posts.items():
        g = gain(k, p, d0, d1)
        if g is None: continue
        tot[p["platform"]] += g; known = True
    daily.append({"date": d0.date().isoformat(), "instagram": tot["instagram"] if known else None,
                  "youtube": tot["youtube"] if known else None})

# ---------------- aggregates ----------------
ser = defaultdict(lambda: {"pieces": 0, "views": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0, "w": [], "s": [], "items": []})
for p in sorted(P, key=lambda p: p["date"]):
    s = ser[p["series"]]
    s["pieces"] += 1
    for f in ("views", "likes", "comments", "shares", "saves"): s[f] += p[f]
    if p["watchedPct"] is not None: s["w"].append(p["watchedPct"])
    if p["skipRate"] is not None: s["s"].append(p["skipRate"])
    s["items"].append({"d": p["date"][:10], "v": p["views"], "id": p["id"]})
series = []
for name, s in ser.items():
    series.append({"name": name, "format": fmt_of(name), "pieces": s["pieces"], "views": s["views"], "likes": s["likes"],
                   "comments": s["comments"], "shares": s["shares"], "saves": s["saves"],
                   "avg": round(s["views"] / s["pieces"]), "median": round(statistics.median([i["v"] for i in s["items"]])),
                   "watched": r1(statistics.mean(s["w"])) if s["w"] else None, "skip": r1(statistics.mean(s["s"])) if s["s"] else None,
                   "items": s["items"]})
series.sort(key=lambda s: s["views"], reverse=True)
hours = [{"hour": h, "n": len(v), "median": round(statistics.median(v)), "avg": round(statistics.mean(v))} for h, v in sorted(hour_v.items())]

ig_l, ig_t = ig_acc.get("latest", {}), ig_acc.get("totals", {})
plat_tot = defaultdict(lambda: defaultdict(int))
for p in posts.values():
    for f in ("views", "likes", "comments", "shares", "saves"):
        plat_tot[p["platform"]][f] += p[f] or 0
    plat_tot[p["platform"]]["posts"] += 1

earn = rj(os.path.join(RAW, "earnings.json"), {"entries": []}) or {"entries": []}
eby = defaultdict(float)
for e in earn.get("entries", []):
    eby[e.get("platform", "other")] += float(e.get("amount", 0))

foll_ig, foll_yt = ig_l.get("followers", 0) or 0, ch.get("subscribers", 0) or 0
def foll_at(platform, before):
    val = None
    for s in hist["snapshots"]:
        if s["t"] <= before and (s.get("f") or {}).get(platform) is not None:
            val = s["f"][platform]
    return val
f_ig0, f_yt0 = foll_at("instagram", midnight.isoformat()), foll_at("youtube", midnight.isoformat())
prev = [s for s in hist["snapshots"] if s["t"] < midnight.isoformat()]

def thin_views():
    """per-post view readings for the app: every 15 min for the last day, hourly before that"""
    out, seen = [], set()
    day = (NOW - timedelta(days=1)).isoformat()
    for x in hist["snapshots"]:
        key = (x["t"][:13] + ":" + str(int(x["t"][14:16]) // 15)) if x["t"] >= day else x["t"][:13]
        if key in seen:
            continue
        seen.add(key); out.append([x["t"], x["v"]])
    return out

def ig_trend():
    if ig_acc.get("trend"):
        return [{"date": d, "reach": r, "followers": f} for d, r, f in ig_acc["trend"]]
    # direct mode: keep the days we already had and add each new day's net follower change from our own readings
    old = list(PREV.get("igTrend") or [])
    have = {r["date"] for r in old}
    closes = {}
    for s in hist["snapshots"]:
        v = (s.get("f") or {}).get("instagram")
        if v is not None:
            closes[s["t"][:10]] = v
    days = sorted(closes)
    for a, b in zip(days, days[1:]):
        if b not in have and b < NOW.date().isoformat():
            old.append({"date": b, "reach": 0, "followers": max(0, closes[b] - closes[a])})
    return sorted(old, key=lambda r: r["date"])[-60:]

# ---------------- extras: YouTube analytics, comments, brand mail, ads (cached between runs) ----------------
ext_path = os.path.join(TOOLS, "extras.enc.json")
extras = {}
if os.path.exists(ext_path):
    try:
        extras = dec(rj(ext_path))
    except Exception as e:
        print("WARN: could not decrypt extras:", e)
for name in ("yt_daily", "comments", "brands", "ads", "connect", "ig_split", "mails", "yt_library", "yt_videos", "dms", "facebook"):
    v = rj(os.path.join(RAW, name + ".json"))
    if v is not None:
        v["_at"] = NOW.isoformat()
        extras[name] = v
wj(ext_path, enc(extras))

by_ig = {v["id"]: pc for pc in P for pl, v in pc["platforms"].items() if pl == "instagram" and v.get("id")}
by_yt = {v["id"]: pc for pc in P for pl, v in pc["platforms"].items() if pl == "youtube" and v.get("id")}
comments_out = []
cm = extras.get("comments") or {}
for t in cm.get("youtube", []):
    top = t.get("topComment") or {}
    if top.get("byChannelOwner"):
        continue
    pc = by_yt.get(t.get("videoId"))
    comments_out.append({"platform": "youtube", "piece": pc["id"] if pc else None, "post": (pc or {}).get("title") or t.get("videoTitle"),
        "author": top.get("author"), "text": top.get("text", "").replace("&quot;", '"').replace("&#39;", "'").replace("&amp;", "&"),
        "likes": top.get("likeCount", 0), "date": top.get("publishedAt"), "replies": t.get("replyCount", 0),
        "replied": any(r.get("byChannelOwner") for r in t.get("replies", [])),
        "reply": next((r.get("text", "").replace("&quot;", '"') for r in t.get("replies", []) if r.get("byChannelOwner")), None),
        "url": "https://www.youtube.com/watch?v=%s&lc=%s" % (t.get("videoId"), t.get("commentId"))})
CM_RE = re.compile(r'^- "(.*)" \((\d+) likes, (\d+) replies, (\d{4}-\d\d-\d\d)(, liked by creator)?\)\s*$')
for code, txt in (cm.get("instagram") or {}).items():
    pc = by_ig.get(code)
    for line in str(txt).splitlines():
        m = CM_RE.match(line.strip())
        if not m:
            continue
        comments_out.append({"platform": "instagram", "piece": pc["id"] if pc else None, "post": (pc or {}).get("title"),
            "author": None, "text": m.group(1), "likes": int(m.group(2)), "date": m.group(4), "replies": int(m.group(3)),
            "replied": int(m.group(3)) > 0, "liked": bool(m.group(5)), "url": "https://www.instagram.com/reel/%s/" % code})
comments_out.sort(key=lambda c: c["date"] or "", reverse=True)
ytd = extras.get("yt_daily") or {}

def split_of(raw):
    """native Meta report -> {"metric": {"STORY": n, "REEL": n, "AD": n, "POST": n, "total": n}}"""
    if not raw:
        return None
    rep = raw.get("nativeReport") or raw
    out = {}
    for m in rep.get("data", []):
        tv = m.get("total_value") or {}
        row = {"total": tv.get("value")}
        for b in tv.get("breakdowns", []):
            for r in b.get("results", []):
                row[(r.get("dimension_values") or ["?"])[0]] = max(0, r.get("value") or 0)
        out[m.get("name")] = row
    q = rep.get("query") or {}
    return {"metrics": out, "since": q.get("since"), "until": q.get("until"), "_at": raw.get("_at")}
ig_split = split_of(extras.get("ig_split"))

data = {
    "app": "Viralens", "updated": NOW.isoformat(), "user": "Alok",
    "channels": [
        {"id": "kathalok", "name": "The Katha Lok", "native": "कथालोक", "status": "live", "tagline": "Indian mythology · Reels & Shorts",
         "accounts": [
             {"platform": "instagram", "handle": "@the_kathalok", "url": "https://www.instagram.com/the_kathalok/", "connected": True,
              "followers": foll_ig, "following": ig_l.get("following"), "posts": ig_l.get("postCount"),
              "views30": ig_t.get("views"), "reach30": ig_t.get("reach"), "likes30": ig_t.get("likes"), "comments30": ig_t.get("comments"),
              "shares30": ig_t.get("shares"), "saves30": ig_t.get("saves"), "gained30": ig_t.get("followersGained"), "lost30": ig_t.get("followersLost"),
              "trackedViews": plat_tot["instagram"]["views"], "trackedPosts": plat_tot["instagram"]["posts"]},
             {"platform": "youtube", "handle": ch.get("handle"), "url": "https://www.youtube.com/@the_kathalok", "connected": True,
              "followers": foll_yt, "views": ch.get("views"), "posts": ch.get("videos"),
              "trackedViews": plat_tot["youtube"]["views"], "trackedPosts": plat_tot["youtube"]["posts"]},
             {"platform": "facebook", "handle": (extras.get("facebook") or {}).get("name") or "Kathalok page",
              "url": (extras.get("facebook") or {}).get("url"), "connected": bool((extras.get("facebook") or {}).get("followers")),
              "followers": (extras.get("facebook") or {}).get("followers"),
              "views": sum((r.get("views") or 0) for r in (extras.get("facebook") or {}).get("reels", []))},
         ]},
        {"id": "eoa", "name": "Earn On Autopilot", "native": "", "status": "not connected", "tagline": "AI automation tutorials",
         "accounts": [{"platform": "youtube", "handle": "@EarnOnAutopilotAI", "connected": False},
                      {"platform": "instagram", "handle": "@earnonautopilotai", "connected": False}]},
        {"id": "aistudio", "name": "AI Studio", "native": "", "status": "coming", "tagline": "Heroic AI imagery", "accounts": []},
    ],
    "totals": {
        "followers": foll_ig + foll_yt,
        "views": (ig_t.get("views") or 0) + (ch.get("views") or 0),
        "trackedViews": sum(p["views"] for p in P),
        "likes": sum(p["likes"] for p in P), "comments": sum(p["comments"] for p in P),
        "shares": sum(p["shares"] for p in P), "saves": sum(p["saves"] for p in P),
        "pieces": len(P), "posts": len(posts), "earnings": round(sum(eby.values()), 2),
    },
    "today": {
        "date": midnight.date().isoformat(),
        "views": sum(today_g.values()), "byPlatform": dict(today_g),
        "yesterday": (lambda d: (d["instagram"] or 0) + (d["youtube"] or 0) if d["instagram"] is not None else None)(daily[-2]),
        "followers": {"instagram": (foll_ig - f_ig0) if f_ig0 is not None else None,
                      "youtube": (foll_yt - f_yt0) if f_yt0 is not None else None},
        "posted": [p["id"] for p in P if p["date"] >= midnight.isoformat()],
        "baseline": prev[-1]["t"] if prev else None,
    },
    "daily": daily,
    "igTrend": ig_trend(),
    "benchmarks": {k: (r1(v) if isinstance(v, float) else v) for k, v in base.items()},
    "series": series, "hours": hours,
    "pieces": sorted(P, key=lambda p: p["date"], reverse=True),
    "earnings": {"currency": "INR", "total": round(sum(eby.values()), 2), "byPlatform": dict(eby), "entries": earn.get("entries", []),
                 "milestones": [{"label": "YouTube · fan-funding tier", "have": foll_yt, "need": 500},
                                {"label": "YouTube · ad-revenue tier", "have": foll_yt, "need": 1000}]},
    "scripts": {k: v for k, v in catalog["scripts"].items() if k in pieces},
    "ytDaily": [{"date": r[0], "views": r[1], "subsGained": r[2], "subsLost": r[3], "minutes": r[4], "likes": r[5], "comments": r[6]} for r in ytd.get("rows", [])],
    "ytSplit": ytd.get("split"), "ytLong": ytd.get("long", []), "ytDailyAt": ytd.get("_at"),
    "comments": comments_out, "commentsAt": cm.get("_at"),
    "brands": (extras.get("brands") or {}).get("items", []), "brandsAt": (extras.get("brands") or {}).get("_at"),
    "ads": extras.get("ads"), "connect": extras.get("connect") or {},
    "followerSnaps": [{"t": x["t"], **x["f"]} for x in hist["snapshots"] if x.get("f")][-2000:],
    # minute-by-minute follower readings from the PC backend (thinned): [[time, instagram, youtube], ...]
    "readings": (rj(os.path.join(RAW, "readings.json"), {}) or {}).get("rows", []),
    # per-post view readings over time (used to estimate which post brought which followers)
    "viewSnaps": thin_views(),
    # Instagram / YouTube / Facebook mail from Gmail (read only)
    "mails": (extras.get("mails") or {}).get("items", []), "mailsAt": (extras.get("mails") or {}).get("_at"),
    # Instagram DMs + Facebook Page messages, and the Facebook Page (from the PC backend, Meta's own API)
    "dms": (extras.get("dms") or {}).get("items"), "dmsAt": (extras.get("dms") or {}).get("_at"),
    "facebook": extras.get("facebook"),
    "ytLibrary": [{"id": v.get("videoId"), "title": v.get("title"), "status": v.get("privacyStatus"), "type": v.get("videoType"),
                   "published": v.get("publishedAt"), "scheduled": v.get("scheduledPublishAt"), "duration": v.get("duration"),
                   "views": v.get("viewCount") or 0, "likes": v.get("likeCount") or 0, "comments": v.get("commentCount") or 0,
                   "thumb": v.get("thumbnailUrl")} for v in (extras.get("yt_library") or {}).get("videos", [])],
    "ytLibraryAt": (extras.get("yt_library") or {}).get("_at"),
    "ytVideoStats": {r[0]: {"views": r[1], "minutes": r[2], "avgSec": r[3], "avgPct": r[4], "subs": r[5]} for r in (extras.get("yt_videos") or {}).get("rows", [])},
    "ytVideoStatsAt": (extras.get("yt_videos") or {}).get("_at"),
    "igSplit": ig_split,
    "schedule": {"refresh": ["08:23", "13:23", "18:23", "23:23"], "replies": ["10:13", "14:13", "19:13", "23:13"], "tz": "Asia/Kolkata"},
}

wj(cat_path, enc(catalog))
wj(os.path.join(APP, "data.enc.json"), enc(data))
if os.environ.get("VANTAGE_DEBUG"):
    wj(os.path.join(RAW, "_debug_data.json"), data)
print(f"pieces={len(P)} posts={len(posts)} scripts={len(data['scripts'])} today={data['today']['views']} followers={data['totals']['followers']}")
