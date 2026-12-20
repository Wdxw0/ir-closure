# -*- coding: utf-8 -*-
"""
Fetch news posts -> filter with the trained classifier -> extract -> merge -> statuses.json / statuses.js

    python update_status.py                  one update
    python update_status.py --loop 10        repeat every 10 minutes
    python update_status.py --demo           build from the bundled sample posts (no internet)
    options: --channel NAME (repeatable)  --pages N  --model model.joblib  --threshold 0.5

Posts are cached in posts_cache.json so each run only needs the newest page or two.
"""
import argparse, json, os, sys, time
from datetime import date, datetime, timedelta, timezone

import extract as X
from provinces import PROVINCES

HERE = os.path.dirname(os.path.abspath(__file__))
TEHRAN = timezone(timedelta(hours=3, minutes=30))
CACHE = os.path.join(HERE, "posts_cache.json")


def tehran_now():
    return datetime.now(TEHRAN).replace(tzinfo=None)


def fetch_channel(channel, pages, delay=0.7, cutoff=None, known=()):
    import requests
    from bs4 import BeautifulSoup
    posts, before = {}, None
    for _ in range(pages):
        url = f"https://t.me/s/{channel}" + (f"?before={before}" if before else "")
        r = None
        for attempt in range(4):                    # a long backfill meets rate limits: wait and try again, never lose what was already read
            try:
                r = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
                r.raise_for_status()
                break
            except Exception:
                r = None
                time.sleep(3 * (attempt + 1))
        if r is None:
            if not posts:
                raise RuntimeError("could not read " + url)
            break
        soup = BeautifulSoup(r.text, "html.parser")
        msgs = soup.select("div.tgme_widget_message[data-post]")
        if not msgs:
            break
        ids = []
        for m in msgs:
            pid = int(m["data-post"].split("/")[-1])
            ids.append(pid)
            body = m.select_one("div.tgme_widget_message_text.js-message_text")
            t = m.select_one("a.tgme_widget_message_date time")
            if not body or not t or not t.get("datetime"):
                continue
            for br in body.find_all("br"):
                br.replace_with("\n")
            dt = datetime.fromisoformat(t["datetime"]).astimezone(TEHRAN).replace(tzinfo=None)
            posts[f"{channel}/{pid}"] = {"id": pid, "time": dt.strftime("%Y-%m-%d %H:%M"),
                                         "text": body.get_text(), "url": f"https://t.me/{channel}/{pid}"}
        before = min(ids)
        page_times = [v["time"] for k, v in posts.items() if v["id"] in ids]
        if cutoff and page_times and min(page_times) < cutoff:
            break                                   # reached far enough back
        if known and all(f"{channel}/{i}" in known for i in ids):
            break                                   # nothing new further back
        time.sleep(delay)
    return posts


def fetch_rss(url):
    """RSS / Atom feed of a news site -> posts (title + summary)."""
    import hashlib, re
    import requests
    from email.utils import parsedate_to_datetime
    from xml.etree import ElementTree as ET
    from bs4 import BeautifulSoup
    r = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    root = ET.fromstring(r.content)
    strip = lambda tag: tag.split("}")[-1]
    posts, host = {}, re.sub(r"^https?://(?:www\.)?([^/]+).*", r"\1", url)
    for it in root.iter():
        if strip(it.tag) not in ("item", "entry"):
            continue
        f = {strip(c.tag): c for c in it}
        title = (f["title"].text or "") if "title" in f else ""
        desc = ((f.get("description") if "description" in f else f.get("summary") if "summary" in f else f.get("content")))
        body = BeautifulSoup((desc.text or "") if desc is not None else "", "html.parser").get_text(" ")
        link = (f["link"].text or f["link"].get("href") or "") if "link" in f else ""
        when = None
        for k in ("pubDate", "published", "updated", "date"):
            if k in f and f[k].text:
                try:
                    when = parsedate_to_datetime(f[k].text)
                except Exception:
                    try:
                        when = datetime.fromisoformat(f[k].text.replace("Z", "+00:00"))
                    except Exception:
                        continue
                break
        if when is None:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        dt = when.astimezone(TEHRAN).replace(tzinfo=None)
        uid = hashlib.md5((link or title).encode()).hexdigest()[:10]
        posts[f"{host}/{uid}"] = {"id": int(uid, 16) % 10**9, "time": dt.strftime("%Y-%m-%d %H:%M"),
                                  "text": (title + "\n" + body).strip(), "url": link or url}
    return posts


def load_sources():
    try:
        return json.load(open(os.path.join(HERE, "sources.json"), encoding="utf-8"))
    except Exception:
        return {"telegram": ["Akhbare_madrs"], "rss": []}


def load_cache():
    try:
        return json.load(open(CACHE, encoding="utf-8"))
    except Exception:
        return {}


KEEP_DAYS = 10      # ordinary posts stay in the cache this long
GRACE_DAYS = 2      # a post that announces closure dates stays until its last date + this many days ("until the end of the month" is still known weeks later)
MAX_KEEP_DAYS = 60  # nothing stays longer than this, whatever dates it names
LAST_DATE = {}      # post url -> last date its closure events cover (filled by build())
N_DAYS = 8          # today + the next 7 days (the calendar in the page)


def build(posts, model, threshold, now):
    events, used = [], 0
    items = sorted(posts.values(), key=lambda p: p["time"])
    keep = items
    if model is not None and items:
        import classifier
        probs = classifier.predict(model, [p["text"] for p in items])
        keep = [p for p, pr in zip(items, probs) if pr >= threshold or X.looks_national(p["text"])]
    for p in keep:
        evs = X.analyze_post(p["text"], datetime.strptime(p["time"], "%Y-%m-%d %H:%M"), p["id"], p["url"])
        if evs:
            used += 1
            LAST_DATE[p["url"]] = max(d for e in evs for d in e.dates)
        events += evs
    days = {}
    for label, d in ((( now.date() + timedelta(days=i)).isoformat(), now.date() + timedelta(days=i)) for i in range(N_DAYS)):
        res = X.build_day(events, d)
        provs = {}
        for pid, v in res.items():
            provs[pid] = {
                "status": v["status"], "level": v["level"], "cities": v["cities"], "except": v["except"],
                "dates": v["dates"], "confirmed_open": v["confirmed_open"], "n_sources": v["n_sources"],
                "updated": v["updated"].replace("T", " ")[:16] if v["updated"] else None,
                "sources": [{"time": x["time"].replace("T", " ")[:16], "url": x["url"], "text": x["text"],
                             "source": x["source"]} for x in v["sources"]],
                "counties": {cid: {**c, "sources": [{**x, "time": x["time"].replace("T", " ")[:16]} for x in c.get("sources", [])]}
                             for cid, c in v["counties"].items()},
            }
        days[label] = {"date": d.isoformat(), "jalali": "%d/%02d/%02d" % X.to_jalali(d), "provinces": provs}
    return {"generated": now.strftime("%Y-%m-%d %H:%M"), "posts_seen": len(items), "sources": source_stats(posts, model, threshold),
            "posts_used": used, "today": now.date().isoformat(), "dates": list(days), "days": days}


def source_stats(posts, model, threshold):
    """per source: posts cached, newest post, posts that produced closure events"""
    stats = {}
    for p in posts.values():
        src = X.source_of(p["url"]) or "?"
        st = stats.setdefault(src, {"posts": 0, "newest": "", "with_events": 0})
        st["posts"] += 1
        st["newest"] = max(st["newest"], p["time"])
        if X.analyze_post(p["text"], datetime.strptime(p["time"], "%Y-%m-%d %H:%M"), p["id"], p["url"]):
            st["with_events"] += 1
    return stats


def write(out):
    s = json.dumps(out, ensure_ascii=False, indent=1)
    open(os.path.join(HERE, "statuses.json"), "w", encoding="utf-8").write(s)
    open(os.path.join(HERE, "statuses.js"), "w", encoding="utf-8").write("window.STATUSES = " + s + ";\n")
    for label, d in out["days"].items():
        c = {}
        for v in d["provinces"].values():
            c[v["status"]] = c.get(v["status"], 0) + 1
        print(f"  {label} {d['date']}: {c}")


def run_once(a, now=None):
    model = None
    mp = os.path.join(HERE, a.model)
    if os.path.exists(mp):
        import classifier
        model = classifier.load(mp)
    else:
        print("  (no model.joblib: running without the classifier gate; run train_model.py)")
    if a.demo:
        from sample_posts import POSTS, SUNDAY_ROUNDUP
        posts = {f"d/{i}": {"id": i, "time": t, "text": x, "url": ""} for i, t, x in list(POSTS) + [SUNDAY_ROUNDUP]}
        now = now or datetime(2026, 12, 7, 9, 0)
    else:
        posts = load_cache()
        cutoff = (tehran_now() - timedelta(days=a.days)).strftime("%Y-%m-%d %H:%M")
        src = load_sources()
        chans = list(dict.fromkeys(a.channel or src.get("telegram", [])))
        configured = list(chans)

        def one(ch):
            mine = {k: v for k, v in posts.items() if k.startswith(ch + "/")}
            deep = bool(mine) and min(v["time"] for v in mine.values()) < cutoff
            return fetch_channel(ch, a.pages, cutoff=cutoff, known=set(mine) if deep else ())

        from concurrent.futures import ThreadPoolExecutor
        print(f"  fetching {len(chans)} channel(s) ...")
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {ch: pool.submit(one, ch) for ch in chans}
            for ch, fut in futs.items():
                try:
                    got = fut.result()
                    posts.update(got)
                    if not got and not any(k.startswith(ch + "/") for k in posts):
                        print(f"  telegram {ch}: NO POSTS (private, renamed, or web preview turned off?)")
                except Exception as e:
                    print(f"  telegram {ch}: FAILED ({e})")
        for url in ([] if a.channel else src.get("rss", [])):
            try:
                posts.update(fetch_rss(url))
            except Exception as e:
                print(f"  rss {url}: FAILED ({e})")
        keep = (tehran_now() - timedelta(days=MAX_KEEP_DAYS)).strftime("%Y-%m-%d")
        posts = {k: v for k, v in posts.items() if v["time"] >= keep}
        json.dump(posts, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)       # saved before reading, so a crash below loses nothing
        now = now or tehran_now()
    print(f"[{now:%Y-%m-%d %H:%M}] {len(posts)} posts")
    out = build(posts, model, a.threshold, now)
    write(out)
    if not a.demo:
        base = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
        grace = (now - timedelta(days=GRACE_DAYS)).strftime("%Y-%m-%d")
        kept = {k: v for k, v in posts.items() if v["time"] >= base or LAST_DATE.get(v["url"], "") >= grace}
        json.dump(kept, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"  cache: {len(kept)} posts kept ({len(kept) - sum(1 for v in posts.values() if v['time'] >= base)} older ones because their closures are still running), {len(posts) - len(kept)} dropped")
    stale = (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
    for name, st in sorted(out["sources"].items(), key=lambda kv: kv[0].lower()):
        flag = "  <-- no post in 3 days, probably dead" if st["newest"] < stale else ""
        print(f"  source {name:<26} {st['posts']:>4} posts, newest {st['newest']}, {st['with_events']:>3} with closure info{flag}")
    if not a.demo:
        have = {n.lower() for n in out["sources"]}
        for ch in configured:
            if ch.lower() not in have:
                print(f"  source {ch:<26}    0 posts  <-- nothing fetched, check the name")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", action="append")
    ap.add_argument("--pages", type=int, default=40, help="max pages per run (stops at 3 days back)")
    ap.add_argument("--days", type=float, default=3, help="how far back to fetch when the saved posts do not reach that far (use 25 for a one-time backfill)")
    ap.add_argument("--model", default="model.joblib")
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--loop", type=float, default=0, help="minutes between updates")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--check", action="store_true", help="same as a normal run; prints how each source in sources.json performs")
    a = ap.parse_args()
    while True:
        run_once(a)
        if not a.loop or a.demo:
            break
        time.sleep(a.loop * 60)


if __name__ == "__main__":
    sys.exit(main())