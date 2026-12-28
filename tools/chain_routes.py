#!/usr/bin/env python3
"""Whole routes of the Chains page against the game: does each attack touch, on which tick, how far apart.

    python3 tools/chain_routes.py --write <game> <directory> [routes a fighter] [seed]     # one file of routes a fighter, for probes/nbneo/chain-hits.lua PROBE_PART=routes PROBE_ROUTES=<file>, and predicted.json
    python3 tools/chain_routes.py --gather <game> <directory ...>                         # with what it wrote (<name>.txt) -> games/<game>/sources/chain-routes.txt
    python3 tools/chain_routes.py --distances <game> <directory>                          # the same files with every attack that touches several times, alone, from six distances; gathered with --gather-distances into chain-distances.txt
    python3 tools/chain_routes.py [--wrong]                                              # score, with the viewer's data built. PASS: "ok" for each game
"""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import chain_hits, chains, slug  # noqa: E402

GAMES = ("vsav", "xmcota", "xmvsf")


def node(game, *arg, lines=None):
    r = subprocess.run(["node", str(ROOT / "tests/chain_play.js"), str(ROOT / "docs/viewer"), game, *map(str, arg)], input=lines, capture_output=True, text=True, check=True)
    return [json.loads(x) for x in r.stdout.splitlines()]


def names(game):
    """id of the page -> what the recorder calls them"""
    if game == "vsav":
        return {slug(n): slug(n).replace("-", "") for n in chains._names()}
    return {slug(n): str(i) for i, n in enumerate(load_pack(game).get("viewer.characters"))}


def write(game, where, count=12, seed=1):
    where, name, by = Path(where), names(game), {}
    where.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(node(game, count, seed)):
        came = [s for s in r["steps"] if s["from"] is not None]
        steps, at = r["route"].split("."), []
        for k in range(len(came)):
            at.append(0 if not k else came[k - 1]["from"] + came[k - 1]["press"])
        way = "jump" if r["where"] == "jump" else "crouch" if steps[0][0] == "c" else "stand"
        keep = {k: r[k] for k in ("who", "where", "gap", "waits")} | {"route": ".".join(steps[:len(came)]), "at": at}
        by.setdefault(r["who"], []).append((json.dumps(keep), "%d|%s|%s|%d|%s" % (i, name[r["who"]], way, r["gap"], " ".join("%s@%d" % q for q in zip(steps, at)))))
    for who, rows in by.items():
        (where / ("%s-%s.routes" % (game, name[who]))).write_text("\n".join(r[1] for r in rows) + "\n")
        (where / ("%s-%s.asked" % (game, name[who]))).write_text("\n".join(r[0] for r in rows) + "\n")
    return by


def distances(game, where):
    where, i = Path(where), 0
    where.mkdir(parents=True, exist_ok=True)
    for who, name in names(game).items():
        asked, routes = [], []
        for way in ("stand", "crouch"):
            for b, versions in chain_hits.hits(game).get(name, {}).get(way, {}).items():
                for gap in (30, 52, 63, 72, 83, 96) if any(len(v[5]) > 1 for v in versions) else ():
                    s = ("c" if way == "crouch" else "") + b.lower()
                    asked.append(json.dumps({"who": who, "where": "ground", "gap": gap, "waits": [], "route": s, "at": [0]}))
                    routes.append("%d|%s|%s|%d|%s@0" % (i, name, way, gap, s))
                    i += 1
        if asked:
            (where / ("%s-%s.routes" % (game, name))).write_text("\n".join(routes) + "\n")
            (where / ("%s-%s.asked" % (game, name))).write_text("\n".join(asked) + "\n")
    print(i, "plays")


def gather(game, *wheres, to="chain-routes.txt"):
    out = ["# Random routes played in the running game (probes/nbneo/chain-hits.lua, PROBE_PART=routes): what was asked for | tick each attack came, c = chained (VSAV also has the start of the attack that follows, without a c) | tick:pixels apart:height at every touch. Made by tools/chain_routes.py --gather"]
    for asked in [f for w in wheres for f in sorted(Path(w).glob(game + "-*.asked"))]:
        ids = [int(x.split("|")[0]) for x in asked.with_suffix(".routes").read_text().splitlines()]
        came = {int(p[2]): p[3:] for p in (x.split("|") for x in asked.with_suffix(".txt").read_text().splitlines()) if p[1] == "routes"}
        out += ["%s|%s" % (q, "|".join(came[i])) for i, q in zip(ids, asked.read_text().splitlines())]
    (ROOT / "games" / game / "sources" / to).write_text("\n".join(out) + "\n")


def played(game, file="chain-routes.txt"):
    for line in (ROOT / "games" / game / "sources" / file).read_text().splitlines():
        if line[0] != "#":
            q, came, met = line.split("|")
            yield json.loads(q), [int(t.rstrip("c")) for i, t in enumerate(came.split()) if not i or t[-1] == "c"], [tuple(map(int, m.split(":"))) for m in met.split()]


def score(game, change=None, file="chain-routes.txt"):
    """(counts, [routes it had wrong]). A route is right when the same attacks touch the same number of times, each within a tick"""
    rows, c, wrong = list(played(game, file)), Counter(), []
    asked = [change(dict(q)) if change else q for q, _, _ in rows]
    for (q, came, met), r in zip(rows, node(game, "-", lines="\n".join(map(json.dumps, asked)))):
        mine, ours = [s["from"] for s in r["steps"] if s["from"] is not None], [(h["tick"], r["x"][h["tick"]]) for h in r["hits"]]
        game_met = [(t - 1, x) for t, x, _ in met]
        same_came = len(mine) == len(came) and all(abs(a - b) <= 2 for a, b in zip(mine, came))
        same_met = len(ours) == len(game_met) and all(abs(a[0] - b[0]) <= 1 for a, b in zip(ours, game_met))
        far = max((abs(a[1] - b[1]) for a, b in zip(ours, game_met)), default=0)
        if any(s.get("doubt") for s in r["steps"]):      # the page says that it does not know
            c["unsure"] += 1
            continue
        c["routes"] += 1
        c["came"] += same_came
        c["touched"] += same_met
        c["exact"] += [m[0] for m in ours] == [m[0] for m in game_met]
        c["near"] += same_met and far <= 6
        c[q["where"], same_met] += 1
        if not same_met:
            wrong.append((q["who"], q["where"], q["gap"], q["route"], q["at"], "page", mine, ours, "game", came, game_met))
    return c, wrong


def main():
    a = sys.argv[1:]
    if a and a[0] == "--write":
        print(sum(map(len, write(a[1], a[2], *map(int, a[3:])).values())), "routes")
    elif a and a[0] == "--gather":
        gather(*a[1:])
    elif a and a[0] == "--distances":
        distances(*a[1:])
    elif a and a[0] == "--gather-distances":
        gather(*a[1:], to="chain-distances.txt")
    else:
        for game in GAMES:
            c, wrong = score(game)
            print("%s: %d routes and %d the page is not sure of. The same attacks came out in %d, touched alike in %d (to the tick %d, within 6 pixels %d)" % (game, c["routes"], c["unsure"], c["came"], c["touched"], c["exact"], c["near"]), {k: v for k, v in c.items() if isinstance(k, tuple)})
            if "--wrong" in a:
                for w in wrong:
                    print("  ", *w)


if __name__ == "__main__":
    main()
