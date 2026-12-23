#!/usr/bin/env python3
"""Fill in games/vsav/sources/kylew-tweets.json -- each tweet's text, date and media links -- from the
FxTwitter mirror (api.fxtwitter.com), which serves a public tweet as JSON with no login.

    python3 tools/kylew_tweets_fetch.py            # fetch every entry whose text is still null, then save
    python3 tools/kylew_tweets_fetch.py --limit 5  # only the first five missing ones

Paced at one request every PACE seconds (FxTwitter publishes no rate limit; this keeps a 244-tweet run
near 12 minutes). On HTTP 429 / 5xx it waits and retries with a growing delay. Resumable: the file is saved
after every tweet, and entries already filled are skipped. A tweet the mirror cannot serve (deleted,
protected) keeps text = null and records why in `fetch.error` -- absent, not empty.
Media are recorded as links (type, url, thumbnail); nothing is downloaded.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "games" / "vsav" / "sources" / "kylew-tweets.json"
API = "https://api.fxtwitter.com/%s/status/%s"
UA = "gouki-research/1.0 (+https://github.com/open-source-arcade/gouki)"
PACE = 3.0
RETRIES = 4


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    delay = 10.0
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                try:
                    return json.load(e)
                except ValueError:
                    return {"code": 404, "message": "NOT_FOUND"}
            if (e.code == 429 or e.code >= 500) and attempt < RETRIES:
                time.sleep(delay)
                delay *= 2
                continue
            return {"code": e.code, "message": str(e.reason)}
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < RETRIES:
                time.sleep(delay)
                delay *= 2
                continue
            return {"code": None, "message": str(e)}


def media_of(tweet):
    out = []
    for m in (tweet.get("media") or {}).get("all") or []:
        out.append({"type": m.get("type"), "url": m.get("url"), "thumbnail": m.get("thumbnail_url")})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    rows = json.loads(LIST.read_text())
    todo = [r for r in rows if r.get("text") is None and not (r.get("fetch") or {}).get("error")]
    if a.limit:
        todo = todo[:a.limit]
    print("%d of %d to fetch" % (len(todo), len(rows)), flush=True)
    ok = bad = 0
    for i, r in enumerate(todo, 1):
        d = get(API % (r["handle"], r["status_id"]))
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        t = (d or {}).get("tweet")
        if d and d.get("code") == 200 and t:
            r["text"] = t.get("text")
            r["date"] = t.get("created_at")
            r["media"] = media_of(t)
            if t.get("quote"):
                r["quote"] = {"url": t["quote"].get("url"), "text": t["quote"].get("text")}
            if t.get("replying_to_status"):
                r["replying_to"] = t["replying_to_status"]
            r["fetch"] = {"via": "api.fxtwitter.com", "on": stamp}
            ok += 1
        else:
            r["fetch"] = {"via": "api.fxtwitter.com", "on": stamp,
                          "error": "%s %s" % ((d or {}).get("code"), (d or {}).get("message"))}
            bad += 1
        LIST.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
        print("%3d/%d %s %s" % (i, len(todo), r["status_id"], "ok" if "error" not in r["fetch"] else r["fetch"]["error"]),
              flush=True)
        if i < len(todo):
            time.sleep(PACE)
    print("done: %d fetched, %d not served" % (ok, bad))
    return 0


if __name__ == "__main__":
    sys.exit(main())
