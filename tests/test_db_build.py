"""The fact database (cps2/db, tools/db_build.py): built for VSAV into a temp dir, it must reproduce known answers,
and its checks must fail when the data is perturbed (rule 4: every check made to fail once)."""
import json
import tempfile
import unittest
from pathlib import Path

from cps2.db import build
from cps2.db import importers, roundtrip
from cps2.gamepack import repo_root


class TestFactDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="gouki-db-test-")
        cls.ctx = build(Path(cls.tmp.name) / "gouki.sqlite", ["vsav"], repo_root())
        cls.conn = cls.ctx.conn

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.tmp.cleanup()

    def one(self, q, *a):
        return self.conn.execute(q, a).fetchone()[0]

    def test_morrigan_is_char_id_5_and_15_characters(self):
        self.assertEqual(self.one("SELECT name FROM character WHERE game='vsav' AND char_id=5"), "Morrigan")
        self.assertEqual(self.one("SELECT count(*) FROM character WHERE game='vsav' AND is_character=1"), 15)
        self.assertEqual(self.one("SELECT name FROM character WHERE game='vsav' AND char_id=0x0B"), "Random Select")

    def test_demitri_idle_pieces_use_his_lp_body_palette(self):
        pretties = {r[0] for r in self.conn.execute(
            "SELECT p.pretty FROM piece_palette_obs o JOIN content_palette cp USING (game, ram_words) "
            "JOIN palette p ON p.game = cp.game AND p.id = cp.palette_id WHERE o.game='vsav' AND o.list=0x134B0A")}
        self.assertIn("Demitri — colour set LP: body", pretties)

    def test_substate_writer_counts_from_the_tools_own_table(self):
        v = json.loads(self.one("SELECT value FROM code_table WHERE file='tools/substate_writers.py' "
                                "AND name='PINNED_COUNTS'"))
        self.assertEqual(v["__pairs__"], [[0x0E, 53], [0x10, 12], [0x12, 55]])

    def test_known_answers_and_counts_pass(self):
        from cps2.db import known
        self.assertEqual(known.check(self.conn, "vsav"), [])
        bad, _ = roundtrip.check_counts(self.conn, repo_root())
        self.assertEqual(bad, [])

    def test_moves_mechanics_and_screen_palettes_answer(self):
        self.assertEqual(self.one("SELECT name FROM stage WHERE game='vsav' AND stage_id=6"), "Red Thirst")
        self.assertEqual(self.one("SELECT count(*) FROM scroll_only_palettes WHERE game='vsav'"), 100)
        self.assertEqual(self.one("SELECT startup FROM move_compare WHERE game='vsav' AND name='Morrigan' "
                                  "AND notation='2LP'"), 5)
        self.assertEqual(self.one("SELECT meter_stocks FROM special_moves WHERE game='vsav' "
                                  "AND move='Direct Scissors'"), 3)
        self.assertIsNone(self.one("SELECT prejump_ticks FROM jump_compare WHERE game='vsav' AND name='Anakaris' "
                                   "AND direction='neutral'"))           # his neutral up is a float: no prejump
        self.assertEqual(self.one("SELECT kind FROM jump_compare WHERE game='vsav' AND name='Anakaris' "
                                  "AND direction='neutral'"), "float")

    def test_new_known_answers_fail_when_perturbed(self):
        """made to fail once, each: one perturbation per new table family must break a known answer or a count."""
        from cps2.db import known
        perturb = [
            "DELETE FROM sprite_snapshot_entry WHERE rowid = (SELECT min(rowid) FROM sprite_snapshot_entry)",
            "UPDATE stage SET name = 'Concrete Cave' WHERE game = 'vsav' AND stage_id = 6",
            "DELETE FROM palette_sheet_tile WHERE rowid = (SELECT min(rowid) FROM palette_sheet_tile)",
            "UPDATE move_value SET value_num = 6 WHERE game = 'vsav' AND char_id = 5 AND notation = '2LP' "
            "AND cell = 'startup'",
            "UPDATE move_meter SET es_capable = 0 WHERE rowid = (SELECT min(rowid) FROM move_meter WHERE es_capable)",
            "UPDATE prejump SET ticks = 3 WHERE game = 'vsav' AND char_id = 6",
            "UPDATE reversal_test SET first_tick = 'first standing tick' WHERE game = 'vsav' AND char_id = 5",
            "DELETE FROM roll_slide WHERE game = 'vsav' AND char_id = 8",
        ]
        if self.one("SELECT count(*) FROM rom WHERE game='vsav'"):
            perturb.append("UPDATE jump_kinematics SET y_vel = y_vel + 1 WHERE game = 'vsav' AND char_id = 7 "
                           "AND direction = 'back'")
            # measured airtime vs the ROM's prediction (jump_timing, probes/nbneo/jump-timing.lua)
            perturb.append("UPDATE jump_timing SET airtime_ticks = airtime_ticks + 1 WHERE game = 'vsav' "
                           "AND char_id = 9 AND direction = 'neutral'")
        perturb += [
            "UPDATE jump_timing SET air_jump = 1 WHERE game = 'vsav' AND char_id = 1 AND direction = 'neutral'",
            "UPDATE prejump SET ticks = 4 WHERE game = 'vsav' AND char_id = 1 AND jump = 'neutral' "
            "AND evidence = 'MEASURED'",
            "DELETE FROM jump_float_phase WHERE game = 'vsav' AND ordinal = 0",
            # measured frame data (normal_measured / move_measured, tools/vsav_frame_data.py)
            "UPDATE normal_measured SET on_hit_adv = 7 WHERE game = 'vsav' AND char_id = 5 AND button = 'LP' "
            "AND stance = 'standing' AND variant = 'near'",
            "UPDATE move_measured SET verdict = 'agree' WHERE rowid = (SELECT min(rowid) FROM move_measured "
            "WHERE game = 'vsav' AND cell = 'startup' AND verdict = 'disagree')",
            "DELETE FROM move_measured WHERE rowid = (SELECT min(rowid) FROM move_measured WHERE game = 'vsav')",
            # measured get-up (getup / getup_leg, tools/vsav_getup.py)
            "UPDATE getup SET getup_ticks = 29 WHERE game = 'vsav' AND char_id = 5",
            "UPDATE getup_leg SET getup_ticks = getup_ticks + 1 WHERE game = 'vsav' AND char_id = 5 "
            "AND leg = 'drive_throw'",
            "UPDATE getup_leg SET down_time = 7 WHERE game = 'vsav' AND char_id = 2 AND leg = 'drive_blade'",
            "DELETE FROM getup_leg WHERE game = 'vsav' AND char_id = 12 AND leg = 'kd_getup'",
        ]
        if self.one("SELECT count(*) FROM rom WHERE game='vsav'"):
            perturb.append("UPDATE getup SET anim_ticks = anim_ticks + 1 WHERE game = 'vsav' AND char_id = 2")
        for q in perturb:
            self.conn.execute("SAVEPOINT s")
            try:
                self.conn.execute(q)
                bad = known.check(self.conn, "vsav")
            finally:
                self.conn.execute("ROLLBACK TO s")
                self.conn.execute("RELEASE s")
            self.assertTrue(bad, q)

    def test_no_email_in_human_answer_columns(self):
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(human_answer)")]
        self.assertNotIn("answered_by", cols)

    def test_unknown_file_kind_is_unclaimed(self):
        claims = importers.assign([("100644", "0" * 40, "games/vsav/new-data.yaml"),
                                   ("100644", "0" * 40, "games/vsav/anims.json")])
        self.assertEqual(claims["games/vsav/new-data.yaml"], [])
        self.assertIn("json", claims["games/vsav/anims.json"])

    def test_a_flipped_byte_fails_the_round_trip(self):
        """made to fail once: perturb a copy of one layer-0 row, the byte check names it."""
        path, data = self.conn.execute("SELECT path, bytes FROM file WHERE path='games/vsav/game.toml'").fetchone()
        flipped = bytearray(data)
        flipped[0] ^= 1
        self.conn.execute("SAVEPOINT s")
        try:
            self.conn.execute("UPDATE file SET bytes=? WHERE path=?", (bytes(flipped), path))
            bad = roundtrip.check_bytes(self.conn, repo_root())
        finally:
            self.conn.execute("ROLLBACK TO s")
            self.conn.execute("RELEASE s")
        self.assertTrue(any(path in b for b in bad), bad)


if __name__ == "__main__":
    unittest.main()
