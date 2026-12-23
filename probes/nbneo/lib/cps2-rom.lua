-- lib/cps2-rom.lua -- program bytes as the game's DATA reads see them, donor mirror included.
--
--   local R = dofile(DIR .. '/lib/cps2-rom.lua')
--   R.u8(a) / R.u16(a) / R.u32(a)   -- nil when no region covers a (ABSENT, never 0)
--   R.is_data_ptr(a)                 -- a plausible animation-record / sprite-list pointer
--
-- Every read here is a DATA read (gouki rule 2): animation records, sprite lists and box tables are reached through
-- (An) addressing, which sees `prog_data` everywhere. On vsavjx a ported character's records live in the donor image
-- mirrored at 0xA00000, which nbneo exposes as `prog_data_mirror` (offset = a - 0xA00000). A reader that bounds a
-- pointer to 0x400000 reads every ported character as "no record" -- the bug class nbneo-rr found three times on
-- 2026-10-05 (code that knows two regions and not the mirror). Use this lib instead of a bare `prog_data` view.
local M = {}
M.MIRROR = 0xA00000
M.DATA_LO = 0x100000      -- below this the program's data pointers do not point (vsavj and the donor alike)

local VIEW, SIZE = {}, nil
local function view(name)
  if VIEW[name] == nil then
    local ok, v = pcall(nb.mem.view, name, 'uint8_t*')
    VIEW[name] = ok and v or false
  end
  return VIEW[name] or nil
end
local function sizes()
  if not SIZE then SIZE = {}; for _, r in ipairs(nb.mem.regions()) do SIZE[r.name] = r.size end end
  return SIZE
end

-- the region and offset a data read of `a` hits, or nil
local function locate(a)
  local S = sizes()
  if a >= M.MIRROR then
    local off = a - M.MIRROR
    if S.prog_data_mirror and off < S.prog_data_mirror then return 'prog_data_mirror', off end
    return nil
  end
  if a >= 0 and S.prog_data and a < S.prog_data then return 'prog_data', a end
  return nil
end
M.locate = locate

function M.u8(a)
  local r, off = locate(a)
  if not r then return nil end
  return nb.mem.u8(view(r), off)
end
function M.u16(a)
  local h, l = M.u8(a), M.u8(a + 1)
  if h == nil or l == nil then return nil end
  return h * 256 + l
end
function M.u32(a)
  local h, l = M.u16(a), M.u16(a + 2)
  if h == nil or l == nil then return nil end
  return h * 65536 + l
end

-- a pointer into program data (stock image or donor mirror), at or above DATA_LO within its image
function M.is_data_ptr(a)
  local r, off = locate(a)
  return r ~= nil and off >= M.DATA_LO
end

return M
