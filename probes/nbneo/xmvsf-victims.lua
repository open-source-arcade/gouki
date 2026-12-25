-- X-Men vs. Street Fighter: does everybody take a hit alike? Ryu, player two, does five attacks to each character, player one.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu). Then, once per character,
--   PROBE_TMP=<that directory> ./nbneo-gui --set xmvsf --rom-dir <roms> --script probes/nbneo/xmvsf-victims.lua 2>&1 | grep -a '^victim|'   # 3 s
--   all of it, sorted by character, is games/xmvsf/sources/victims.txt
--   PASS: five lines and no ERR. On the ground a heavy punch holds for 36f*10 36*24, a light one 36f*10 36*14, a blocked one 24fg*10 24g*13.
-- victim|character|attack|ticks from the contact on, as xmvsf-contacts.lua writes them
local X=dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua') local P,W,B=X.P,X.W,X.B
nb.task(function() local ok,e=pcall(function() nb.step(60)
 for _,m in ipairs{{'HP','ground','5','HP'},{'LP','ground','5','LP'},{'cHK','ground','2','HK'},{'Shoryuken','ground','623','HP'},{'HP blocked','ground','5','HP'}} do
  assert(nb.state.load(os.getenv('PROBE_TMP')..'/fight.nbs')) X.hold() nb.mem.set_u16(W,0x400C,350) nb.mem.set_u16(W,0x440C,412) for _=1,40 do X.step() end
  local keys,l,hit=X.script(2,m,0),{},false
  for t=1,200 do X.hold(keys[t] or {},m[1]=='HP blocked' and {'p1 left'} or {}) X.step() local p=P[1] local a=X.u8(p+0xA0)
   if a==0x36 or X.u8(p+0x11C)>0 then hit=true end
   if hit then l[#l+1]=X.word(p) if (a==0 or a==2) and #l>5 then break end end end
  X.say('victim|'..(X.u16(P[1]+0x52)/2)..'|'..m[1]..'|'..X.runs(l)) end
end) if not ok then X.say('ERR '..tostring(e)) end nb.emu.quit(0) end,'victim')
