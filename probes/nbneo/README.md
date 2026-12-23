# probes/nbneo — Lua probes run inside nbneo-rr, headless

These are not `tools/` (stdlib Python, run on a bare clone). They need a built
`nbneo-gui` and a ROM, and they read the machine live: the decrypted opcode
view through `nb.dbg.disasm`, the data view through `nb.mem.view('prog_data')`.
Each file's header carries the exact command; output lines are prefixed so a
run can be grepped. Findings they produced live in `wiki/tiddlers/`, tagged
`MEASURED` with the command beside the number.

```
NBNEO=~/dev/anita/nbneo-rr        # or a worktree with build/nbneo-gui
cd $NBNEO && unset DISPLAY I3SOCK SWAYSOCK
timeout 120 xvfb-run -a ./build/nbneo-gui --set mvsc --rom-dir ~/ROMs \
    --script ~/dev/gouki/probes/nbneo/debug-block-mvsc.lua 2>&1 | grep '^m|'
```

`--set` is the FBNeo driver short name (`mvsc`, `vsavj`, `sfa3`, `mshvsf`,
`xmvsf` all exist in nbneo's `d_cps2.cpp`). Never on display `:1`.

## Every automated run passes `--config`

`nbneo-gui` writes `nbneo.conf` and `layout.ini` (beside it) back on exit. A probe run without `--config` therefore
rewrites the user's `~/.config/nbneo/nbneo.conf` -- window geometry drifted to the Xvfb window's all through
2026-09-20 until the user noticed. Copy a config to the scratchpad once (`speed = 1`) and pass
`--config <scratch>/nbcfg/nbneo.conf` to every headless run; the tour's `tour/run.sh` copies its own config to a
temp dir per run for the same reason.
