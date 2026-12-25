#!/usr/bin/env python3
"""Run every check this repo has, in order, and stop at the first failure.

    python3 tools/check_all.py

Runs, in order:
    python3 -m unittest discover -s tests
    python3 tools/deps.py --check
    python3 tools/doc_links.py
    python3 tools/docs_check.py
    python3 tools/control.py --check
    python3 tools/palmod_import.py --game sfa3 --check
    python3 tools/peon2_import.py --check
    python3 tools/anim_from_rom.py --check
    python3 tools/palmod_kb_drift.py --check
    python3 tools/phobos_docs_import.py --check
    python3 tools/attempt_block_wiki.py --check
    python3 tools/throw_reach.py --check
    python3 tools/substate_writers.py --check
    python3 tools/meter_costs.py --check
    python3 tools/vsav_special_anims.py --check
    python3 tools/interaction_dictionary.py --check
    python3 tools/vsav_palettes.py --check
    python3 tools/vsav_anim_export.py --check
    python3 tools/vsav_normal_variants.py --check
    python3 hacks/vsavjx/tools/port_anim_export.py --check
    python3 tools/vsav_palette_census.py --check
    python3 tools/vsav_representative_sprites.py --check
    python3 tools/vsav_palette_sheets.py --check
    python3 tools/vsav_palette_snapshots.py --check
    python3 tools/vsav_stage_snapshots.py --check
    python3 tools/vsavae_diff.py --check
    python3 tools/vsavae15_rebase.py --check
    python3 hacks/vsavjx/tools/overwrites-check.py --check
    python3 hacks/vsavjx/tools/verify_pyron.py
    python3 hacks/vsavjx/tools/id-mask-check.py
    python3 tools/set_map.py --check
    python3 tools/gen-annotations.py --check
    python3 tools/vsav_jump_timing.py --check
    python3 tools/vsav_frame_data.py --check
    python3 tools/gen_tour.py --check
    python3 tools/move_boxes.py --check
    python3 tools/vsav_anim_labels.py --check
    python3 tools/viewer_build.py --check
    python3 tools/vsav_getup.py --check
    python3 tools/crash_report.py --check
    python3 tools/db_build.py --check --quiet
    python3 tools/db_schema.py --check
    python3 tools/human_tasks.py --check
    python3 tools/wiki_build.py --check

Each check runs as its own subprocess (its own real invocation, not an
imported function) so this reproduces exactly what a human running the
commands above by hand would see. Output streams through as it happens.

EXPECTATIONS. A pass prints `all checks ok` and exits 0. A failure prints
which check failed and exits 1 without running the checks after it. A check
that exits 77 SKIPPED (an input it needs is absent, and it said which); that
is reported by name and the run goes on.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.gamepack import repo_root  # noqa: E402

CHECKS = [
    ("unittest", [sys.executable, "-m", "unittest", "discover", "-s", "tests"]),
    ("deps", [sys.executable, "tools/deps.py", "--check"]),
    ("doc_links", [sys.executable, "tools/doc_links.py"]),
    ("docs_check", [sys.executable, "tools/docs_check.py"]),
    ("control", [sys.executable, "tools/control.py", "--check"]),
    ("palmod_import", [sys.executable, "tools/palmod_import.py", "--game", "sfa3", "--check"]),
    ("peon2_import", [sys.executable, "tools/peon2_import.py", "--check"]),
    ("anim_from_rom", [sys.executable, "tools/anim_from_rom.py", "--check"]),
    ("palmod_kb_drift", [sys.executable, "tools/palmod_kb_drift.py", "--check"]),
    ("phobos_docs_import", [sys.executable, "tools/phobos_docs_import.py", "--check"]),
    ("attempt_block_wiki", [sys.executable, "tools/attempt_block_wiki.py", "--check"]),
    ("throw_reach", [sys.executable, "tools/throw_reach.py", "--check"]),
    ("substate_writers", [sys.executable, "tools/substate_writers.py", "--check"]),
    ("meter_costs", [sys.executable, "tools/meter_costs.py", "--check"]),
    ("vsav_special_anims", [sys.executable, "tools/vsav_special_anims.py", "--check"]),
    ("interaction_dictionary", [sys.executable, "tools/interaction_dictionary.py", "--check"]),
    ("vsav_palettes", [sys.executable, "tools/vsav_palettes.py", "--check"]),
    ("vsav_anim_export", [sys.executable, "tools/vsav_anim_export.py", "--check"]),
    ("vsav_normal_variants", [sys.executable, "tools/vsav_normal_variants.py", "--check"]),
    ("vsavjx_port_anims", [sys.executable, "hacks/vsavjx/tools/port_anim_export.py", "--check"]),
    ("vsav_palette_census", [sys.executable, "tools/vsav_palette_census.py", "--check"]),
    ("vsav_representative_sprites", [sys.executable, "tools/vsav_representative_sprites.py", "--check"]),
    ("vsav_palette_sheets", [sys.executable, "tools/vsav_palette_sheets.py", "--check"]),
    ("vsav_palette_snapshots", [sys.executable, "tools/vsav_palette_snapshots.py", "--check"]),
    ("vsav_stage_snapshots", [sys.executable, "tools/vsav_stage_snapshots.py", "--check"]),
    ("vsavae_diff", [sys.executable, "tools/vsavae_diff.py", "--check"]),
    ("vsavae15_rebase", [sys.executable, "tools/vsavae15_rebase.py", "--check"]),
    ("vsavjx_overwrites", [sys.executable, "hacks/vsavjx/tools/overwrites-check.py", "--check"]),
    ("vsavjx_verify_pyron", [sys.executable, "hacks/vsavjx/tools/verify_pyron.py"]),
    ("vsavjx_id_masks", [sys.executable, "hacks/vsavjx/tools/id-mask-check.py"]),
    ("set_map", [sys.executable, "tools/set_map.py", "--check"]),
    ("gen_annotations", [sys.executable, "tools/gen-annotations.py", "--check"]),
    ("vsav_jump_timing", [sys.executable, "tools/vsav_jump_timing.py", "--check"]),
    ("vsav_frame_data", [sys.executable, "tools/vsav_frame_data.py", "--check"]),
    ("gen_tour", [sys.executable, "tools/gen_tour.py", "--check"]),
    ("move_boxes", [sys.executable, "tools/move_boxes.py", "--check"]),
    ("vsav_anim_labels", [sys.executable, "tools/vsav_anim_labels.py", "--check"]),
    ("vsav_unlisted_sprites", [sys.executable, "tools/vsav_unlisted_sprites.py", "--check"]),
    ("vsav_object_art", [sys.executable, "tools/vsav_object_art.py", "--check"]),
    ("viewer_build", [sys.executable, "tools/viewer_build.py", "--check"]),
    ("vsav_getup", [sys.executable, "tools/vsav_getup.py", "--check"]),
    ("crash_report", [sys.executable, "tools/crash_report.py", "--check"]),
    ("db_build", [sys.executable, "tools/db_build.py", "--check", "--quiet"]),
    ("db_schema", [sys.executable, "tools/db_schema.py", "--check"]),
    ("human_tasks", [sys.executable, "tools/human_tasks.py", "--check"]),
    ("wiki_build", [sys.executable, "tools/wiki_build.py", "--check"]),
]


def main(argv=None) -> int:
    root = repo_root()
    for name, cmd in CHECKS:
        print(f"-- {name} " + "-" * (60 - len(name)), flush=True)
        result = subprocess.run(cmd, cwd=root)
        if result.returncode == 77:
            print(f"SKIPPED: {name} (exit 77)", flush=True)
            continue
        if result.returncode != 0:
            print(f"\nFAIL: {name} check failed (exit {result.returncode})", file=sys.stderr)
            return 1
    print("\nall checks ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
