-- tour-define.lua -- put a gouki measurement tour into a RUNNING nbneo's Tours panel, to be watched.
--
--   cd ~/dev/anita/nbneo-rr && TOUR=<gouki>/probes/nbneo/tours/measure-demitri-close-5hp.lua \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --config <a copy of nbneo.conf> \
--     --script <gouki>/probes/nbneo/tour-define.lua
--   then: Tours panel > tour/measure-demitri-close-5hp > START; Next at each stop.
--
-- WHY A SCRIPT. nbneo loads tours only from its own lua/tours and lua/studies at launch, and gouki does not write into
-- nbneo-rr. nb.tour.define(tbl) is the same call that loader makes, and the panel lists every defined tour each frame.
-- `nb.tour._file` is set first, exactly as the loader sets it, so the Tours panel shows THIS file's source with the
-- running step highlighted (the walker asserts the highlight is on the tour's `run` line).
-- TOUR_DEFINE_CHECK=1 quits after defining (exit 0 if defined, 1 if refused): a headless check that the table loads.
local path = assert(os.getenv('TOUR'), 'TOUR is required')
nb.tour._file = path
local ok, tbl = pcall(dofile, path)
local defined, why = false, nil
if ok then defined, why = nb.tour.define(tbl) else why = tbl end
io.stderr:write(('tour| define %s: %s\n'):format(path, defined and ('ok -- ' .. tbl.name) or ('REFUSED -- ' .. tostring(why))))
io.stderr:flush()
if os.getenv('TOUR_DEFINE_CHECK') == '1' then
  nb.task(function() nb.emu.quit(defined and 0 or 1) end, 'tour define check')
end
