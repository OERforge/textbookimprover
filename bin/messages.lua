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
-- \x0a, and the characters that show text in another order, \u202e: the
-- ones lib/projectpaths.py's shown and lines write so in what the
-- programs say.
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

function M.one_line(text)
  if not utf8.len(text) then
    -- Not UTF-8, a file name's undecodable bytes among the rest: each
    -- byte that isn't ASCII, since which are a character's isn't told.
    text = text:gsub('[\128-\255]', byte)
  end
  text = text:gsub('[\0-\8\10-\31\127]', byte)
  text = text:gsub('\194([\128-\159])', byte)
  -- U+2028 to U+202E, and U+2066 to U+2069.
  text = text:gsub('\226\128([\168-\174])', function(c)
    return ('\\u%04x'):format(0x2000 + c:byte() - 128)
  end)
  text = text:gsub('\226\129([\166-\169])', function(c)
    return ('\\u%04x'):format(0x2040 + c:byte() - 128)
  end)
  return text
end

function M.say(text)
  io.stderr:write(M.one_line(text), '\n')
end

return M
