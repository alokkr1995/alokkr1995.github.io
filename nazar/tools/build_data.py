#!/usr/bin/env python3
"""Build data.json for the NAZAR app from raw platform exports.

Usage: python3 build_data.py RAW_DIR OUT_JSON
RAW_DIR holds:
  ig_posts.json    vidIQ vidiq_instagram_my_post_analytics (mediaType=all, limit=50) raw result
  ig_account.json  {"latest":{followers,following,postCount},"totals":{...},"trend":[[date,reach,followersGained],...]}
  yt.json          {"channel":{...},"videos":[[id,publishedAt,views,likes,comments,title],...]}
  earnings.json    optional {"entries":[{"date","platform","channel","amount","note"}]}
"""
import json, sys, os, re
from datetime import datetime, timezone, timedelta
from collections import defaultdict

IST = timezone(timedelta(hours=5, minutes=30))
raw, out = sys.argv[1], sys.argv[2]

def load(name, default=None):
    p = os.path.join(raw, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)

# order matters: first match wins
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

def series_of(text):
    t = (text or "").lower()
    for name, pat in SERIES:
        if re.search(pat, t, re.I):
            return name
    return "Other"

def clean_title(caption):
    first = (caption or "").strip().split("\n")[0]
    first = re.sub(r"#\S+", "", first).strip()
    return (first[:110] + "…") if len(first) > 110 else first

def ist(ts):
    ts = ts.replace("+0000", "+00:00").replace("Z", "+00:00")
    return datetime.fromisoformat(ts).astimezone(IST)

posts = []

# ---------- Instagram ----------
igp = load("ig_posts.json", {}) or {}
for p in igp.get("posts", []):
    m = {}
    ins = p.get("insights") or {}
    for x in ins.get("data", []):
        try:
            m[x["name"]] = x["values"][0]["value"]
        except Exception:
            pass
    d = ist(p["timestamp"])
    cap = p.get("caption", "")
    posts.append({
        "platform": "instagram", "channel": "kathalok", "id": p["id"],
        "date": d.isoformat(), "title": clean_title(cap), "series": series_of(cap),
        "views": m.get("views", 0) or 0, "reach": m.get("reach", 0) or 0,
        "likes": m.get("likes", 0) or 0, "comments": m.get("comments", 0) or 0,
        "shares": m.get("shares", 0) or 0, "saves": m.get("saved", 0) or 0,
        "url": p.get("permalink"), "thumb": p.get("thumbnail_url") or p.get("media_url"),
        "type": p.get("media_product_type", "").lower(),
    })

# ---------- YouTube ----------
yt = load("yt.json", {}) or {}
for v in yt.get("videos", []):
    vid, ts, views, likes, comments, title = v
    d = ist(ts)
    posts.append({
        "platform": "youtube", "channel": "kathalok", "id": vid,
        "date": d.isoformat(), "title": re.sub(r"#\S+", "", title).strip(),
        "series": series_of(title), "views": views, "likes": likes,
        "comments": comments, "shares": 0, "saves": 0,
        "url": f"https://www.youtube.com/shorts/{vid}",
        "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg", "type": "short",
    })

posts.sort(key=lambda p: p["date"], reverse=True)

# ---------- Series ----------
ser = defaultdict(lambda: {"posts": 0, "views": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0, "best": None})
for p in posts:
    s = ser[p["series"]]
    s["posts"] += 1
    for k in ("views", "likes", "comments", "shares", "saves"):
        s[k] += p[k]
    if s["best"] is None or p["views"] > s["best"]["views"]:
        s["best"] = {"title": p["title"], "views": p["views"], "url": p["url"], "platform": p["platform"]}
series = []
for name, s in ser.items():
    s["name"] = name
    s["avg"] = round(s["views"] / s["posts"]) if s["posts"] else 0
    series.append(s)
series.sort(key=lambda s: s["views"], reverse=True)

# ---------- Best posting hour (Instagram) ----------
hours = defaultdict(list)
for p in posts:
    if p["platform"] == "instagram":
        hours[datetime.fromisoformat(p["date"]).hour].append(p["views"])
def median(xs):
    xs = sorted(xs); n = len(xs)
    return 0 if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)
hour_stats = sorted(
    [{"hour": h, "posts": len(v), "avg": round(median(v))} for h, v in hours.items()],
    key=lambda x: x["hour"])
# use median per hour to avoid one viral reel skewing it
best_hour = None
cand = [(h, median(v), len(v)) for h, v in hours.items() if len(v) >= 2]
if cand:
    best_hour = max(cand, key=lambda x: x[1])[0]

# ---------- Accounts ----------
iga = load("ig_account.json", {}) or {}
ig_latest = iga.get("latest", {})
ig_tot = iga.get("totals", {})
ig_trend = [{"date": d, "reach": r, "followers": f} for d, r, f in iga.get("trend", [])]
ch = yt.get("channel", {})

ig_posts = [p for p in posts if p["platform"] == "instagram"]
yt_posts = [p for p in posts if p["platform"] == "youtube"]

# ---------- Earnings ----------
earn = load("earnings.json", {"entries": []}) or {"entries": []}
by_platform = defaultdict(float)
for e in earn.get("entries", []):
    by_platform[e.get("platform", "other")] += float(e.get("amount", 0))
earnings = {
    "currency": "INR",
    "total": round(sum(by_platform.values()), 2),
    "byPlatform": {k: round(v, 2) for k, v in by_platform.items()},
    "entries": earn.get("entries", []),
    "milestones": [
        {"platform": "youtube", "label": "YouTube Partner Program · fan funding tier",
         "items": [{"label": "Subscribers", "have": ch.get("subscribers", 0), "need": 500}]},
        {"platform": "youtube", "label": "YouTube Partner Program · ad revenue tier",
         "items": [{"label": "Subscribers", "have": ch.get("subscribers", 0), "need": 1000}]},
    ],
}

now = datetime.now(IST)
top = max(posts, key=lambda p: p["views"]) if posts else None
last7 = [p for p in posts if datetime.fromisoformat(p["date"]) >= now - timedelta(days=7)]

insights = []
if top:
    insights.append({"k": "Top reel ever", "v": f"{top['title']}", "n": top["views"], "url": top["url"]})
if series:
    insights.append({"k": "Strongest series", "v": series[0]["name"], "n": series[0]["views"]})
    by_avg = max([s for s in series if s["posts"] >= 3] or series, key=lambda s: s["avg"])
    insights.append({"k": "Best avg per reel", "v": by_avg["name"], "n": by_avg["avg"]})
if best_hour is not None:
    insights.append({"k": "Best posting hour (IST)", "v": f"{best_hour:02d}:00 – {best_hour + 1:02d}:00", "n": None})

data = {
    "app": "NAZAR",
    "updated": now.isoformat(),
    "totals": {
        "followers": (ig_latest.get("followers", 0) or 0) + (ch.get("subscribers", 0) or 0),
        "views": (ig_tot.get("views", 0) or 0) + (ch.get("views", 0) or 0),
        "likes": ig_tot.get("likes", 0) + sum(p["likes"] for p in yt_posts),
        "comments": ig_tot.get("comments", 0) + sum(p["comments"] for p in yt_posts),
        "shares": ig_tot.get("shares", 0),
        "saves": ig_tot.get("saves", 0),
        "posts": len(posts),
        "views7d": sum(p["views"] for p in last7),
        "earnings": earnings["total"],
    },
    "channels": [
        {
            "id": "kathalok", "name": "The Katha Lok", "native": "कथालोक", "status": "live",
            "tagline": "Indian mythology · Shorts & Reels",
            "platforms": {
                "instagram": {
                    "handle": "@the_kathalok", "url": "https://www.instagram.com/the_kathalok/",
                    "followers": ig_latest.get("followers", 0), "following": ig_latest.get("following", 0),
                    "posts": ig_latest.get("postCount", 0),
                    "views30": ig_tot.get("views", 0), "reach30": ig_tot.get("reach", 0),
                    "likes30": ig_tot.get("likes", 0), "comments30": ig_tot.get("comments", 0),
                    "shares30": ig_tot.get("shares", 0), "saves30": ig_tot.get("saves", 0),
                    "gained30": ig_tot.get("followersGained", 0), "lost30": ig_tot.get("followersLost", 0),
                    "trend": ig_trend,
                },
                "youtube": {
                    "handle": ch.get("handle"), "url": "https://www.youtube.com/@the_kathalok",
                    "subscribers": ch.get("subscribers", 0), "views": ch.get("views", 0),
                    "videos": ch.get("videos", 0),
                },
                "facebook": {"handle": "Kathalok", "status": "not tracked yet"},
            },
            "series": series,
            "hours": hour_stats,
        },
        {"id": "eoa", "name": "Earn On Autopilot", "native": "", "status": "not connected",
         "tagline": "AI automation tutorials", "handles": {"youtube": "@EarnOnAutopilotAI", "instagram": "@earnonautopilotai"}},
        {"id": "aistudio", "name": "AI Studio", "native": "", "status": "setting up",
         "tagline": "Heroic AI imagery", "handles": {}},
    ],
    "posts": posts,
    "earnings": earnings,
    "insights": insights,
}

os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
print(f"wrote {out}: {len(posts)} posts, {len(series)} series, followers={data['totals']['followers']}")
