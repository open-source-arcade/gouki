-- lib/json-write.lua -- a small JSON ENCODER for probe output files (nbneo's Lua has no JSON library in scope).
--
--   local J = dofile(DIR .. '/lib/json-write.lua')
--   io.open(path, 'w'):write(J.encode(tbl, '  '))
--
-- Object keys are written SORTED, so two captures of the same machine are byte-identical files and diff cleanly.
-- A Lua table is an ARRAY when its keys are exactly 1..n (n >= 1) and an OBJECT otherwise; J.EMPTY_ARRAY and
-- J.EMPTY_OBJECT disambiguate an empty table. J.NULL writes `null` -- the way to say a field was looked for and is
-- ABSENT (gouki rule 1), which a missing key cannot say. Numbers that are integers are written without a fraction;
-- NaN/inf are refused (JSON has no spelling for them).
local M = {}
M.NULL = setmetatable({}, { __tostring = function() return 'null' end })
M.EMPTY_ARRAY = setmetatable({}, { __tostring = function() return '[]' end })
M.EMPTY_OBJECT = setmetatable({}, { __tostring = function() return '{}' end })

local ESC = { ['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f', ['\n'] = '\\n', ['\r'] = '\\r',
              ['\t'] = '\\t' }
local function str(s)
  return '"' .. s:gsub('[%c"\\]', function(c) return ESC[c] or ('\\u%04x'):format(c:byte()) end) .. '"'
end

local function is_array(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  if n == 0 then return false end
  for i = 1, n do if t[i] == nil then return false end end
  return true
end

local function enc(v, ind, cur, out)
  local tv = type(v)
  if v == M.NULL or v == nil then out[#out + 1] = 'null'
  elseif v == M.EMPTY_ARRAY then out[#out + 1] = '[]'
  elseif v == M.EMPTY_OBJECT then out[#out + 1] = '{}'
  elseif tv == 'boolean' then out[#out + 1] = tostring(v)
  elseif tv == 'number' then
    assert(v == v and v ~= math.huge and v ~= -math.huge, 'json-write: NaN/inf has no JSON spelling')
    if v == math.floor(v) and math.abs(v) < 2 ^ 53 then out[#out + 1] = ('%d'):format(v)
    else out[#out + 1] = ('%.17g'):format(v) end
  elseif tv == 'string' then out[#out + 1] = str(v)
  elseif tv == 'table' then
    local nxt = ind and (cur .. ind) or ''
    local nl = ind and ('\n' .. nxt) or ''
    local sep = ind and ': ' or ':'
    if is_array(v) then
      -- short arrays of scalars stay on one line: register lists, PC rings and byte rows read better that way
      local flat = true
      for _, x in ipairs(v) do if type(x) == 'table' and x ~= M.NULL then flat = false; break end end
      out[#out + 1] = '['
      for i, x in ipairs(v) do
        if i > 1 then out[#out + 1] = ',' end
        if not flat then out[#out + 1] = nl elseif i > 1 and ind then out[#out + 1] = ' ' end
        enc(x, ind, nxt, out)
      end
      if not flat and ind then out[#out + 1] = '\n' .. cur end
      out[#out + 1] = ']'
    else
      local keys = {}
      for k in pairs(v) do
        assert(type(k) == 'string', 'json-write: object key must be a string, got ' .. type(k))
        keys[#keys + 1] = k
      end
      table.sort(keys)
      out[#out + 1] = '{'
      for i, k in ipairs(keys) do
        if i > 1 then out[#out + 1] = ',' end
        out[#out + 1] = nl .. str(k) .. sep
        enc(v[k], ind, nxt, out)
      end
      if ind then out[#out + 1] = '\n' .. cur end
      out[#out + 1] = '}'
    end
  else error('json-write: cannot encode a ' .. tv) end
end

function M.encode(v, indent)
  local out = {}
  enc(v, indent, '', out)
  return table.concat(out)
end
return M
