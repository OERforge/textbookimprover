-- messages.lua -- what a filter says as a run goes, loaded with dofile by
-- each filter that says anything: one line on standard error, whatever
-- it holds.
--
-- A page's file name, a picture's, a link, and a page's words can hold
-- any character. Pandoc writes a message as it's given, so an escape
-- character in a name reached the terminal, which acts on one, and what
-- came after a line break in a name was a line of its own, as if the
-- filter had said it (measured, 2026-12-23). So each control character
-- but a tab is written as its escape, \x1b, and so are a line break,
-- \x0a, the characters that show text in another order, \u202e, and
-- those that draw nothing where they can hold words no one sees,
-- \U000e0041: the ones lib/projectpaths.py's shown and lines write so in
-- what the programs say.
--
-- Copyright 2026 Robert Szarka
--
-- This program is free software: you can redistribute it and/or modify
-- it under the terms of the GNU General Public License as published by
-- the Free Software Foundation, either version 3 of the License, or
-- any later version.
--
-- This program is distributed in the hope that it will be useful,
-- but WITHOUT ANY WARRANTY; without even the implied warranty of
-- MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
-- GNU General Public License for more details.
--
-- You should have received a copy of the GNU General Public License
-- along with this program.  If not, see <https://www.gnu.org/licenses/>.

local M = {}

local function byte(c) return ('\\x%02x'):format(c:byte()) end

-- The characters always shown as their escapes, first and last of each
-- range, in order: projectpaths._CONTROLS', and a line break.
local SHOWN = { {0x0, 0x8}, {0xa, 0x1f}, {0x7f, 0x9f}, {0x2028, 0x202e},
                {0x2066, 0x2069}, {0xe0000, 0xe0fff} }
-- Those that draw nothing, shown so where three or more stand together:
-- projectpaths._UNSEEN's.
local UNSEEN = { {0xad, 0xad}, {0x34f, 0x34f}, {0x61c, 0x61c}, {0x115f, 0x1160},
                 {0x17b4, 0x17b5}, {0x180b, 0x180f}, {0x200b, 0x200f},
                 {0x2060, 0x2065}, {0x206a, 0x206f}, {0x3164, 0x3164},
                 {0xfe00, 0xfe0f}, {0xfeff, 0xfeff}, {0xffa0, 0xffa0},
                 {0xfff0, 0xfffb}, {0x1bca0, 0x1bca3}, {0x1d173, 0x1d17a} }

local function among(code, ranges)
  for _, range in ipairs(ranges) do
    if code <= range[2] then return code >= range[1] end
  end
  return false
end

local function escape(code)
  return (code < 0x100 and '\\x%02x' or code < 0x10000 and '\\u%04x' or '\\U%08x'):format(code)
end

function M.one_line(text)
  if not utf8.len(text) then
    -- Not UTF-8, a file name's undecodable bytes among the rest: each
    -- byte that isn't ASCII, since which are a character's isn't told.
    text = text:gsub('[\128-\255]', byte)
  end
  if not text:find('[\0-\8\10-\31\127-\255]') then return text end
  local said, unseen = {}, {}
  local function ended()
    if #unseen == 0 then return end
    for _, code in ipairs(unseen) do
      said[#said + 1] = #unseen > 2 and escape(code) or utf8.char(code)
    end
    unseen = {}
  end
  for _, code in utf8.codes(text) do
    if among(code, UNSEEN) then
      unseen[#unseen + 1] = code
    else
      ended()
      said[#said + 1] = among(code, SHOWN) and escape(code) or utf8.char(code)
    end
  end
  ended()
  return table.concat(said)
end

-- The characters that a reader sees as a space or a line break: every
-- character for which Python's str.isspace returns true.
local SPACE = { {0x9, 0xd}, {0x1c, 0x20}, {0x85, 0x85}, {0xa0, 0xa0}, {0x1680, 0x1680},
                {0x2000, 0x200a}, {0x2028, 0x2029}, {0x202f, 0x202f}, {0x205f, 0x205f},
                {0x3000, 0x3000} }

-- Return true if text, which must be UTF-8, has no visible character:
-- only spaces, characters that one_line always shows as escapes (SHOWN),
-- and characters that draw nothing (UNSEEN).
function M.blank(text)
  for _, code in utf8.codes(text) do
    if not (among(code, SPACE) or among(code, SHOWN) or among(code, UNSEEN)) then
      return false
    end
  end
  return true
end

function M.say(text)
  io.stderr:write(M.one_line(text), '\n')
end

return M
