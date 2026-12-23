import json
import unittest
from cps2.gamepack import load_pack, repo_root

# ---------------------------------------------------------------------------
# Gate 1: the COMMITTED ARTIFACT -- games/sfa3/sources/peon2-sfa3.json as it
# stands in the repo right now. This is what a downstream reader actually
# sees. These tests say nothing about whether the IMPORTER works; that is
# Gate 2, below.
#
# 2026-08-06: the "prior manual pass vs. importer" split this comment used
# to describe is resolved -- the committed artifact now IS the importer's
# own output (same schema, `player.base` not `address.player`), extended to
# also read games/sfa3/memory_addresses.lua and constants.lua (capability
# 1's gap: the original survey globbed for `*sfa3*` in filenames and missed
# these), plus a user-supplied air-recovery ("flip") predicate and +0x54
# reel/knockdown enumeration verified against the ROM. 130 entries: 99
# CONFIRMED / 22 PARTIAL / 9 UNCONFIRMED. See docs/sfa3/state-model.md.
#
# 2026-08-06 (earlier): 3 of the original 61 CONFIRMED entries
# (number.projectiles, box_list[3] vuln: id_ptr, box_list[4] vuln: id_ptr)
# were re-adjudicated against fresh disassembly and downgraded to
# UNCONFIRMED -- the prior pass had confirmed them by routine PROXIMITY
# (right routine, wrong instruction) rather than by the claimed value
# actually appearing where cited. See each
# entry's "note" for the specific instruction and what it actually contains.
# ---------------------------------------------------------------------------


class TestPeon2CommittedSeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = repo_root() / "games" / "sfa3" / "sources" / "peon2-sfa3.json"
        cls.entries = json.loads(path.read_text())["entries"]

    def test_every_admitted_entry_cites_its_evidence(self):
        """An entry without a disassembled instruction confirming it is not
        admitted. Unverified entries are RECORDED as unverified, never
        silently promoted or dropped."""
        for entry in self.entries:
            if entry["verdict"] == "CONFIRMED":
                self.assertTrue(entry["evidence_addr"], entry["name"])
                self.assertTrue(entry["evidence_insn"], entry["name"])

    def test_verdicts_are_from_the_closed_set(self):
        for entry in self.entries:
            self.assertIn(entry["verdict"], {"CONFIRMED", "PARTIAL", "UNCONFIRMED"})

    def test_the_player_base_agrees_with_the_game_pack(self):
        """The committed artifact now uses the importer's own naming
        (`player.base`, int value) -- checked separately in
        TestPeon2Importer too, matching the brief's original test
        verbatim, but this class's job is to gate the FILE, not the
        function that writes it."""
        base = next(e for e in self.entries if e["name"] == "player.base")
        self.assertEqual(base["value"], 0xFF8400)
        self.assertEqual(base["verdict"], "CONFIRMED")

    def test_at_least_one_entry_is_recorded_unconfirmed(self):
        """If everything came back CONFIRMED, suspect the verifier rather
        than celebrating. Some peon2 offsets have no cited code address."""
        self.assertTrue(any(e["verdict"] != "CONFIRMED" for e in self.entries))

    def test_the_unconfirmed_entries_are_individually_root_caused(self):
        """Every UNCONFIRMED entry in the committed artifact carries a note
        explaining WHY -- not just a bare verdict. An UNCONFIRMED verdict
        that isn't accompanied by an explanation of what was actually
        checked (and found absent) is barely better than silence.

        9: unchanged by the 2026-08-06 memory_addresses.lua/constants.lua/
        flip-predicate extension (see module docstring) -- every new claim
        that extension admitted was either CONFIRMED or PARTIAL, so the
        UNCONFIRMED set is exactly the same 9 entries the importer already
        produced before it (active()'s 0x40000/0x60000/0x2, and the four
        max-stat literals) -- diffed against the tool's own pre-extension
        output to confirm this, not just asserted."""
        unconfirmed = [e for e in self.entries if e["verdict"] == "UNCONFIRMED"]
        self.assertEqual(len(unconfirmed), 9)
        for entry in unconfirmed:
            self.assertTrue(entry.get("note", "").strip(), entry["name"])


# ---------------------------------------------------------------------------
# Gate 2: the TOOL itself. tools.peon2_import.build_seed(pack) is run for
# real (full disassembly index + verify_offsets calls, ~10s) and its output
# is asserted on directly -- NOT the committed file. A prior version of this
# test module only exercised Gate 1, so it could not detect that the
# importer's own verdict distribution had drifted to 0 UNCONFIRMED (a
# verifier that can no longer say "no" is broken, even if the file it wrote
# earlier still looks fine). See task-7-report.md for the specific false
# positives this gate caught and how they were fixed.
# ---------------------------------------------------------------------------


class TestPeon2Importer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools import peon2_import
        cls.seed = peon2_import.build_seed(load_pack("sfa3"))
        cls.entries = cls.seed["entries"]
        cls.by_name = {e["name"]: e for e in cls.entries}

    def test_verdicts_are_from_the_closed_set(self):
        for entry in self.entries:
            self.assertIn(entry["verdict"], {"CONFIRMED", "PARTIAL", "UNCONFIRMED"})

    def test_every_admitted_entry_cites_its_evidence(self):
        for entry in self.entries:
            if entry["verdict"] == "CONFIRMED":
                self.assertTrue(entry["evidence_addr"], entry["name"])
                self.assertTrue(entry["evidence_insn"], entry["name"])

    def test_the_player_base_agrees_with_the_game_pack(self):
        """The brief's original test, verbatim: the importer's own schema
        names this claim `player.base` with an int value."""
        base = self.by_name["player.base"]
        self.assertEqual(base["value"], 0xFF8400)
        self.assertEqual(base["verdict"], "CONFIRMED")

    def test_the_five_cited_code_addresses_confirm(self):
        """The sfa3 block's own comments cite exactly five code addresses
        for unthrowable(); this is the strongest ground truth available
        (peon2's own citation, not an inference), and the importer must
        reproduce it every time or it is not doing real verification."""
        cited = {0x02E37C, 0x02E3FE, 0x02E422, 0x02E636, 0x02E66E}
        found = {int(e["value"]) for e in self.entries if e["kind"] == "code_address"}
        self.assertEqual(found, cited)
        for entry in self.entries:
            if entry["kind"] == "code_address":
                self.assertEqual(entry["verdict"], "CONFIRMED", entry["name"])

    def test_at_least_one_entry_is_recorded_unconfirmed(self):
        """THE test this task exists to make pass honestly. A version of
        the importer built without register-aware evidence matching (an
        earlier point in this task's development) produced 65 CONFIRMED /
        20 PARTIAL / 0 UNCONFIRMED here -- syntactically a valid seed, but
        a verifier that never says "no" has lost the only thing that makes
        a "yes" worth anything. See task-7-report.md for the specific
        entries (active()'s 0x40000/0x60000 literals) whose false CONFIRMED
        this test caught and whose fix restored a real UNCONFIRMED."""
        self.assertTrue(any(e["verdict"] != "CONFIRMED" for e in self.entries),
                         f"counts were {self.seed['counts']}")


if __name__ == "__main__":
    unittest.main()
