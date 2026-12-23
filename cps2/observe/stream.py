"""Read and validate an observe stream (JSONL from probes/nbneo/lib/observe.lua).

A stream is: one `header`; per leg a `leg` record, its `tick` records (k = 1..n, one per MainGameLoop top 0x008E0C)
and `exec` records (a registered PC ran during tick k), then a `leg_end`; finally one `end` record.

REFUSED (raise Refused, never a partial read):
  * the header's schema is not SCHEMA;
  * the `end` record is missing (the run died) or says void (a guard tripped in the recorder);
  * a tick's speed byte differs from the header's speed_expected -- re-checked here, so a recorder that forgot to
    void still cannot hand this a wrong-speed stream;
  * a leg's tick records are not exactly k = 1..ticks, or disagree with its leg_end count, or its tick hook hit count.
"""
import json
from pathlib import Path

SCHEMA = "gouki.observe/1"


class Refused(Exception):
    pass


class Leg:
    def __init__(self, name, spec):
        self.name, self.spec = name, spec
        self.ticks, self.execs, self.end = [], [], None

    def rows(self):
        """tick records, index 0 = k 1"""
        return self.ticks

    def tick(self, k):
        return self.ticks[k - 1]

    def events(self, pc=None, player=None, reg="a6"):
        out = [e for e in self.execs if (pc is None or e["pc"] == pc)]
        if player is not None:
            out = [e for e in out if e.get(reg) == player]
        return out


class Stream:
    def __init__(self, header, legs, end, path=None):
        self.header, self.legs, self.end, self.path = header, legs, end, path

    @property
    def run(self):
        return self.header.get("run")

    @property
    def scenario(self):
        return self.header.get("scenario") or {}

    def leg(self, name):
        return self.legs.get(name)


def parse(lines, path=None, allow_void=False):
    header, legs, end, cur = None, {}, None, None
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError as e:
            raise Refused("%s:%d: not JSON (%s)" % (path, n, e))
        t = r.get("t")
        if t == "header":
            header = r
        elif t == "leg":
            cur = Leg(r["leg"], r.get("spec") or {})
            legs[cur.name] = cur
        elif t == "tick":
            legs[r["leg"]].ticks.append(r)
        elif t == "exec":
            legs[r["leg"]].execs.append(r)
        elif t == "leg_end":
            legs[r["leg"]].end = r
        elif t == "end":
            end = r
        else:
            raise Refused("%s:%d: unknown record type %r" % (path, n, t))
    if header is None:
        raise Refused("%s: no header" % path)
    if header.get("schema") != SCHEMA:
        raise Refused("%s: schema %r, this reader is %r" % (path, header.get("schema"), SCHEMA))
    if end is None:
        raise Refused("%s: no end record -- the run did not finish" % path)
    if end.get("void") and not allow_void:
        raise Refused("%s: VOID -- %s" % (path, "; ".join(end.get("reasons") or ["(no reason given)"])))
    want = header.get("speed_expected")
    for leg in legs.values():
        ks = [t["k"] for t in leg.ticks]
        if ks != list(range(1, len(ks) + 1)):
            raise Refused("%s: leg %s tick records are not k = 1..n" % (path, leg.name))
        if leg.end is None:
            raise Refused("%s: leg %s has no leg_end" % (path, leg.name))
        if leg.end["ticks"] != len(ks) or leg.end["tick_hits"] != len(ks):
            raise Refused("%s: leg %s: %d tick records, leg_end says %s, tick hook hits %s"
                          % (path, leg.name, len(ks), leg.end["ticks"], leg.end["tick_hits"]))
        if not allow_void:
            for t in leg.ticks:
                if t["sp"] != want:
                    raise Refused("%s: leg %s tick %d: speed byte 0x%02X, header expects 0x%02X"
                                  % (path, leg.name, t["k"], t["sp"], want))
    return Stream(header, legs, end, path)


def read(path, allow_void=False):
    path = Path(path)
    return parse(path.read_text().splitlines(), path=str(path), allow_void=allow_void)
