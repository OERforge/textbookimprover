-- deck-hidden.lua -- a deck's slides headed {.hidden}: loaded with dofile
-- by deck-html.lua, for a deck's page and its reveal.js presentation,
-- deck-pdf.lua, for its PDF, and deck-pptx.lua, for its PowerPoint file,
-- so that every target finds the same slides. lib/decks.py's
-- hidden_slides finds them so too, for split-pages.py and for what the
-- run says.
--
-- A heading of the slide level or above (any heading, where the level is
-- 0) whose classes hold hidden hides what it heads, in every target and
-- with every Pandoc: a slide's heading its slide, up to the next heading
-- of the slide level or above or a horizontal rule, which begins a slide;
-- a section's heading its section, its slides with it, up to the next
-- heading of its level or above. A page, a presentation, and a PDF leave
-- it out (drop), and a link to a place in it is its words; a PowerPoint
-- file hides each of its slides as PowerPoint hides one (mark, which
-- lib/pptxtarget.py finishes), as the project's PowerPoint reader leaves
-- a hidden slide of a PowerPoint deck out of every output. Pandoc 3.15's
-- PowerPoint writer hides a slide whose heading has the class, and a
-- section's title slide but not its slides, and its other writers show
-- them; before 3.15 every writer showed them. A Markdown target keeps the
-- class, so its file reads back to the deck.
--
-- Slides are found where Pandoc's slide writers find them: in the deck's
-- blocks and in its divs, but for its ::: notes divs, not in a list, a
-- quotation, or a table. A heading below the slide level is a slide's
-- content, and its class does nothing here.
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

M.CLASS = 'hidden'
-- What mark puts first in a hidden slide's title, for pptxtarget.py's
-- HIDDEN_MARK: private-use characters around a word, which no deck's own
-- text holds by chance, though an icon font's glyph may be one of them.
M.MARK = '\u{E008}oer-hidden\u{E009}'

local function is_notes(block)
  return block.t == 'Div' and block.classes:includes('notes')
end

local function slide_heading(block, level)
  return block.t == 'Header' and (level <= 0 or block.level <= level)
end

-- Whether a div holds a slide's or a section's beginning, through the
-- divs in it.
local function holds_slides(blocks, level)
  for _, block in ipairs(blocks) do
    if slide_heading(block, level) or block.t == 'HorizontalRule' then return true end
    if block.t == 'Div' and not is_notes(block) and holds_slides(block.content, level) then
      return true
    end
  end
  return false
end

-- Walks the deck's blocks in reading order, the hidden heading it's under
-- carried across divs. visit(block, hidden, emptied) gives what a block
-- becomes: hidden is true where the block is in a hidden slide or
-- section. A slide's or a section's heading, and a horizontal rule, are
-- visited once the state is known for them; a div that holds one is
-- walked into, and kept with what's left of it, or, where nothing is,
-- visited itself, emptied, its content visited already. Returns the blocks
-- and how many headings began hiding what they head.
local function walk(blocks, level, visit)
  local hiding, starts = nil, 0
  local function go(list)
    local out = pandoc.Blocks({})
    for _, block in ipairs(list) do
      if slide_heading(block, level) then
        if hiding and (level <= 0 or block.level <= hiding) then hiding = nil end
        if not hiding and block.classes:includes(M.CLASS) then
          hiding = block.level
          starts = starts + 1
        end
      elseif block.t == 'HorizontalRule' and hiding and (level <= 0 or hiding >= level) then
        hiding = nil
      end
      if block.t == 'Div' and not is_notes(block) and holds_slides(block.content, level) then
        local inner = go(block.content)
        if #inner > 0 then
          block.content = inner
          out:insert(block)
        else
          out:extend(visit(block, true, true))
        end
      else
        out:extend(visit(block, hiding ~= nil))
      end
    end
    return out
  end
  local out = go(blocks)
  return out, starts
end

-- Whether any heading the walk would take as a slide's or a section's
-- has the class: a deck without one is left as it is.
local function any_hidden(blocks, level)
  for _, block in ipairs(blocks) do
    if slide_heading(block, level) and block.classes:includes(M.CLASS) then return true end
    if block.t == 'Div' and not is_notes(block) and any_hidden(block.content, level) then
      return true
    end
  end
  return false
end

-- The deck's blocks without its hidden slides and sections, and each link
-- to a place in them made its words; and how many headings hid one.
function M.drop(blocks, level)
  if not any_hidden(blocks, level) then return blocks, 0 end
  local ids = {}
  local function gone(element)
    if element.identifier and element.identifier ~= '' then ids[element.identifier] = true end
  end
  local kept, count = walk(blocks, level, function(block, hidden, emptied)
    if not hidden then return { block } end
    gone(block)
    if not emptied then pandoc.Blocks({ block }):walk({ Block = gone, Inline = gone }) end
    return {}
  end)
  kept = kept:walk({
    Link = function(link)
      local target = link.target
      if target:sub(1, 1) == '#' and ids[target:sub(2)] then return link.content end
    end,
  })
  return kept, count
end

-- The deck's blocks with each slide of a hidden slide or section titled
-- with MARK first, its heading's class taken off, so that the writer
-- hides none itself and pptxtarget.py hides each (show="0"), whatever
-- Pandoc writes it: a slide a horizontal rule begins there, which has no
-- heading, is given one holding MARK alone, which pptxtarget.py takes out
-- with its shape. And how many headings hid what they head.
function M.mark(blocks, level)
  if not any_hidden(blocks, level) then return blocks, 0 end
  return walk(blocks, level, function(block, hidden)
    if slide_heading(block, level) then
      block.classes = block.classes:filter(function(c) return c ~= M.CLASS end)
      if hidden then block.content:insert(1, pandoc.Str(M.MARK)) end
      return { block }
    end
    if hidden and block.t == 'HorizontalRule' and level > 0 then
      return { pandoc.Header(level, { pandoc.Str(M.MARK) }) }
    end
    return { block }
  end)
end

return M
