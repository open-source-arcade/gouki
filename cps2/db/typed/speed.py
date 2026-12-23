"""Game speed as cycle math: ticks are what the game counts, frames are derived -- from the ROM, never measured.

  speed_setting  one row per test-menu GAME SPEED row (0xFF80A3): the frameskip pattern byte it selects (0xFF8116),
                 read from the speed table (game.toml [speed] speed_table, its view declared there)
  speed_pattern  one row per pattern byte: the 32-bit pattern, its set bits, and ticks per drawn frame 32/(32-bits).
                 Bit n set means the tick whose counter (0xFF8081 & 31) is n is not drawn (0x008E62), so a set bit
                 adds a tick to a frame without adding a frame
  tick_frames    for each pattern byte a menu row reaches, each starting counter position 0..31 and each duration
                 1..tick_frames_max ticks: the frames drawn while those ticks run (ticks minus the undrawn ones)
  frames_at_speed (view) per pattern byte and duration: the fewest, most and mean frames over the 32 positions

Everything here is ROM-derived (evidence ROM). Frame data in this database is stored in TICKS (wiki "VSAV Frame Data
-- Measured at Normal Speed"); a frame figure is a join to frames_at_speed, which is why a tick count never depends on
the operator's speed setting and a frame count always does.

  -- Demitri's close 5HP startup in ticks, and in frames at every speed the menu offers
  SELECT s.menu_row, s.speed_byte, n.startup AS ticks, f.frames_min, f.frames_max
  FROM normal_measured n JOIN speed_setting s ON s.game = n.game
  JOIN frames_at_speed f ON f.game = n.game AND f.speed_byte = s.speed_byte AND f.ticks = n.startup
  WHERE n.game = 'vsav' AND n.char_id = 1 AND n.button = 'HP' AND n.stance = 'standing' AND n.variant = 'near';
"""
from . import builder, insert

SCHEMA = """
CREATE TABLE speed_setting (
    game TEXT NOT NULL, menu_row INTEGER NOT NULL, speed_byte INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, menu_row));
CREATE TABLE speed_pattern (
    game TEXT NOT NULL, speed_byte INTEGER NOT NULL, pattern INTEGER NOT NULL, bits INTEGER NOT NULL,
    ticks_per_frame REAL NOT NULL,      -- 32 / (32 - bits)
    reachable INTEGER NOT NULL,         -- 1 when some test-menu row selects it
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, speed_byte));
CREATE TABLE tick_frames (
    game TEXT NOT NULL, speed_byte INTEGER NOT NULL, start_pos INTEGER NOT NULL, ticks INTEGER NOT NULL,
    frames INTEGER NOT NULL,            -- drawn frames while `ticks` ticks run from counter position start_pos
    evidence TEXT NOT NULL, source_path TEXT NOT NULL,
    PRIMARY KEY (game, speed_byte, start_pos, ticks)) WITHOUT ROWID;
CREATE VIEW frames_at_speed AS
SELECT game, speed_byte, ticks, min(frames) AS frames_min, max(frames) AS frames_max,
       round(avg(frames), 3) AS frames_mean
FROM tick_frames GROUP BY game, speed_byte, ticks;
"""
TABLES = ("speed_setting", "speed_pattern", "tick_frames")
SOURCE = "games/%s/game.toml"


def drawn(pattern: int, start: int, ticks: int) -> int:
    """frames drawn while `ticks` ticks run from counter position `start` (a set bit = that tick is not drawn)."""
    return sum(1 for t in range(start, start + ticks) if not (pattern >> (t % 32)) & 1)


@builder("speed", SCHEMA, TABLES, order=44)
def build(conn, pack, ctx):
    g = pack.id
    base = pack.opt("speed.pattern_table")
    if base is None:
        return
    src = SOURCE % g
    rom = {v: conn.execute("SELECT bytes FROM rom WHERE game = ? AND view = ?", (g, v)).fetchone()
           for v in {pack.get("speed.speed_table_view"), pack.get("speed.pattern_table_view")}}
    if not all(rom.values()):
        return
    sv, pv = rom[pack.get("speed.speed_table_view")][0], rom[pack.get("speed.pattern_table_view")][0]
    st = pack.get("speed.speed_table")
    rows_menu = [{"game": g, "menu_row": r, "speed_byte": sv[st + r], "evidence": "ROM", "source_path": src}
                 for r in range(pack.get("speed.speed_menu_rows"))]
    reach = {r["speed_byte"] & 0x0F for r in rows_menu}
    pats = {}
    rows_pat = []
    for k in range(pack.get("speed.pattern_count")):
        p = int.from_bytes(pv[base + 4 * k:base + 4 * k + 4], "big")
        pats[k] = p
        bits = bin(p).count("1")
        rows_pat.append({"game": g, "speed_byte": k, "pattern": p, "bits": bits,
                         "ticks_per_frame": round(32 / (32 - bits), 6), "reachable": int(k in reach),
                         "evidence": "ROM", "source_path": src})
    tmax = pack.get("speed.tick_frames_max")
    rows_tf = [{"game": g, "speed_byte": k, "start_pos": s, "ticks": n, "frames": drawn(pats[k], s, n),
                "evidence": "ROM", "source_path": src}
               for k in sorted(reach) for s in range(32) for n in range(1, tmax + 1)]
    insert(conn, "speed_setting", rows_menu)
    insert(conn, "speed_pattern", rows_pat)
    insert(conn, "tick_frames", rows_tf)
