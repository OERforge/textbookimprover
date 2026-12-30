--[[
html-raw.lua

Runs when an HTML page is read with raw_html on, which is how every HTML
page is read here: with it off, Pandoc's reader fetches each <iframe>
over the network to read what it framed into the page (Readers/HTML.hs,
pIframe). The price is that every tag the reader has no element for
arrives as a fragment of raw markup. This filter deals with those, and
does nothing else, so it can run on a page a person finished as well as
on a source:

  - Raw HTML goes. raw_html is on so that the reader fetches nothing
    (see convert.py), and the price is that every tag the reader has no
    element for arrives as a fragment of markup: <footer>, </footer>,
    <nav epub:type="toc">, and a stray </code> the author never opened,
    which the writers pass through and which made an EPUB that was not
    well-formed. Dropping the fragment keeps what was between the tags,
    which is what the reader does with raw_html off. An <iframe> becomes
    an "embed": a Div (a Span, inline) with class embed that carries the
    iframe's attributes and holds a link to what it framed, named by its
    title. target-blocks.lua decides at render time: an HTML target gets
    the <iframe> back, the EPUB and anything else the link, since a
    reading system can't be relied on to load a remote frame. A frame
    with no title is given one, which WCAG 4.1.2 wants of it anyway.
    A <video> or an <audio> becomes the Image a Markdown page's
    ![A dot crosses the screen.](clip.mp4) is, its captions kept beside
    it (players.lua).
    What was dropped is counted on stderr, by tag.

Copyright 2026 Robert Szarka

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
]]

-- A style without its last semicolon and the white space around it, as
-- gsub('%s*;%s*$', '') takes them, found from the end: that pattern,
-- tried at each place in a stranger's run of spaces, costs its square.
local function without_semicolon(text)
  local k = #text
  while k > 0 and text:find('^%s', k) do k = k - 1 end
  if k == 0 or text:sub(k, k) ~= ';' then return text end
  k = k - 1
  while k > 0 and text:find('^%s', k) do k = k - 1 end
  return text:sub(1, k)
end

local say = dofile(pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE),
                                      'messages.lua' })).say

local players = dofile(pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE),
                                          'players.lua' }))

local dropped = {}

local function raw_tag(text)
  return text:match('^%s*<%s*/?%s*([%w:-]+)')
end

local function unescape(value)
  return (value:gsub('&quot;', '"'):gsub('&#39;', "'"):gsub('&lt;', '<')
                :gsub('&gt;', '>'):gsub('&amp;', '&'))
end

-- The attributes of an opening tag, in order, as pairs. A bare attribute
-- (allowfullscreen) has its own name as its value.
local function tag_attributes(text)
  -- The name found alone: '^%s*<%s*[%w:-]+(.-)/?>%s*$' read the rest
  -- again for each shorter name, the square of a stranger's long one.
  local after = text:match('^%s*<%s*[%w:-]+()')
  local body = after and text:sub(after):match('^(.-)/?>%s*$') or ''
  local pairs_ = {}
  -- Read from a place in the body, not a copy of the rest of it for each
  -- attribute, which cost the square of a stranger's tag of thousands.
  local at = 1
  while true do
    local name, after = body:match('^%s*([%w:_.-]+)()', at)
    if name == nil then break end
    at = after
    local value
    local quoted, after2 = body:match('^%s*=%s*"([^"]*)"()', at)
    if quoted == nil then quoted, after2 = body:match("^%s*=%s*'([^']*)'()", at) end
    if quoted == nil then quoted, after2 = body:match('^%s*=%s*([^%s>]+)()', at) end
    if quoted then value, at = unescape(quoted), after2
    else value = name end
    pairs_[#pairs_ + 1] = { name:lower(), value }
  end
  return pairs_
end

-- The page a reader can open in place of a video player's frame. An
-- embed address opened on its own shows YouTube's "Video unavailable"
-- page, which only links onward; the link in an EPUB, or anywhere else a
-- frame can't be, goes straight to the video. YouTube (its no-cookie
-- domain too, a playlist, a start time) and Vimeo; any other frame's
-- link is its own address.
local YOUTUBE = { ['youtube.com'] = true, ['www.youtube.com'] = true,
                  ['m.youtube.com'] = true, ['youtube-nocookie.com'] = true,
                  ['www.youtube-nocookie.com'] = true }

local function watch_url(src)
  local host, path, query = src:match('^%a*:?//([^/?#]+)([^?#]*)%??([^#]*)')
  if not host then return src end
  host = host:lower()
  if YOUTUBE[host] then
    local id = path:match('^/embed/([^/]+)$')
    if id == 'videoseries' then
      local list = query:match('list=([^&]+)')
      if list then return 'https://www.youtube.com/playlist?list=' .. list end
    elseif id then
      local url = 'https://www.youtube.com/watch?v=' .. id
      local start = query:match('start=(%d+)')
      return start and (url .. '&t=' .. start .. 's') or url
    end
  elseif host == 'player.vimeo.com' then
    local id = path:match('^/video/(%d+)')
    if id then return 'https://vimeo.com/' .. id end
  end
  return src
end

local function framed(text, block)
  local attributes, src, title = tag_attributes(text), nil, nil
  for _, pair in ipairs(attributes) do
    if pair[1] == 'src' then src = pair[2] end
    if pair[1] == 'title' then title = pair[2] end
  end
  if src == nil or src == '' then return nil end
  if title == nil or title == '' then
    title = 'Embedded content at ' .. (src:match('^%a*:?//([^/?#]+)') or src)
    attributes[#attributes + 1] = { 'title', title }
  end
  -- A frame's width and height are a whole number of pixels, and nothing
  -- else: embed code often writes width="1200px" or width="100%", and
  -- OpenStax's books height="371.4", which HTML rejects. Pixels lose
  -- their unit and are rounded; anything else becomes a style.
  local kept, style = {}, {}
  for _, pair in ipairs(attributes) do
    local name, value = pair[1], pair[2]
    if name == 'width' or name == 'height' then
      local pixels = value:match('^%s*(%d+%.?%d*)%s*px%s*$')
        or value:match('^%s*(%d+%.?%d*)%s*$')
      if pixels then
        kept[#kept + 1] = { name, tostring(math.floor(tonumber(pixels) + 0.5)) }
      elseif value:match('%S') then
        style[#style + 1] = name .. ': ' .. value
      end
    elseif name ~= 'style' then
      kept[#kept + 1] = pair
    end
  end
  for _, pair in ipairs(attributes) do
    if pair[1] == 'style' and pair[2]:match('%S') then
      table.insert(style, 1, without_semicolon(pair[2]))
    end
  end
  if #style > 0 then kept[#kept + 1] = { 'style', table.concat(style, '; ') } end
  attributes = kept
  local attr = pandoc.Attr('', { 'embed' }, attributes)
  local link = pandoc.Link(title, watch_url(src))
  if block then return pandoc.Div({ pandoc.Para({ link }) }, attr) end
  return pandoc.Span({ link }, attr)
end

-- Kept as they are: tags the reader has no element for that are valid
-- in HTML and in an EPUB's XHTML and mean something. <details> and
-- <summary> are how a book hides an answer until it's asked for;
-- dropped, the answer sat open on the page.
local KEEP = { details = true, summary = true }

local function raw_html(el, block)
  if el.format ~= 'html' then return nil end
  local tag = (raw_tag(el.text) or ''):lower()
  if KEEP[tag] then return nil end
  if tag == 'iframe' and not el.text:match('^%s*</') then
    local embed = framed(el.text, block)
    if embed then return embed end
  end
  if players.TAGS[tag] then
    return players.mark(tag, el.text:match('^%s*</') ~= nil, el.text:match('/%s*>%s*$') ~= nil,
                        tag_attributes(el.text), block)
  end
  if tag ~= '' then dropped[tag] = (dropped[tag] or 0) + 1 end
  -- Pandoc's reader had no element for an <aside> before 3.10, and a book's
  -- notes are often asides that links name: its id is on an anchor there.
  if tag == 'aside' and block and not el.text:match('^%s*</') then
    for _, pair in ipairs(tag_attributes(el.text)) do
      if pair[1] == 'id' and pair[2] ~= '' then
        return pandoc.Div({}, pandoc.Attr(pair[2], { 'anchor' }))
      end
    end
  end
  return {}
end

function RawInline(el) return raw_html(el, false) end
function RawBlock(el) return raw_html(el, true) end

-- A <summary> may hold phrasing content only, and both readers make its
-- text a paragraph: <summary><p>Answer</p></summary>. A paragraph alone
-- between the tags is plain text again.
local function raw_is(block, pattern)
  return block and block.t == 'RawBlock' and block.format == 'html'
    and block.text:lower():match(pattern) ~= nil
end

function Blocks(blocks)
  local played = players.gather(blocks, true)
  local changed = played ~= nil
  blocks = played or blocks
  for i = 2, #blocks - 1 do
    if blocks[i].t == 'Para' and raw_is(blocks[i - 1], '^%s*<summary[%s>]')
        and raw_is(blocks[i + 1], '^%s*</summary') then
      blocks[i] = pandoc.Plain(blocks[i].content)
      changed = true
    end
  end
  return changed and blocks or nil
end

function Inlines(inlines) return players.gather(inlines, false) end

-- doc with the tags of a <video> or an <audio> that made no player gone
-- (players.lua), its words kept, and a word of each, of a page's first
-- few: markdown-html.lua asks it of what it reads, as Pandoc does below.
local NAMED, unnamed = 5, 0
function WithoutStrays(doc)
  local swept, strays = players.swept(doc)
  local input = PANDOC_STATE.input_files[1] or '-'
  for _, stray in ipairs(strays) do
    local tag, src, closed = stray[1], stray[2], stray[3]
    dropped[tag] = (dropped[tag] or 0) + 1
    if tag == 'video' or tag == 'audio' then
      unnamed = unnamed + 1
      if unnamed <= NAMED then
        say(('[html-raw] WARNING: %s: a <%s>%s is left out, and only the words inside it '
          .. 'kept: %s.'):format(input:match('[^/\\]+$') or input, tag,
            src and (' (' .. pandoc.text.sub(src, 1, 80) .. ')') or '',
            closed and 'it names no file a page can play'
            or 'it has no closing tag beside it'))
      elseif unnamed == NAMED + 1 then
        say(('[html-raw] WARNING: %s: and more like it, not named here.')
          :format(input:match('[^/\\]+$') or input))
      end
    end
  end
  return swept
end

local function report_dropped()
  local names = {}
  for tag in pairs(dropped) do names[#names + 1] = tag end
  if #names == 0 then return end
  table.sort(names)
  local parts = {}
  for _, tag in ipairs(names) do
    parts[#parts + 1] = ('%s x%d'):format(tag, dropped[tag])
  end
  -- The file's name, not its path: what Pandoc reads is often a repaired
  -- copy in a temporary directory.
  local input = PANDOC_STATE.input_files[1] or '-'
  say(('[html-raw] %s: raw tags dropped, their contents kept: %s')
    :format(input:match('[^/\\]+$') or input, table.concat(parts, ', ')))
end


function Pandoc(doc)
  doc = WithoutStrays(doc)
  report_dropped()
  -- The record of where a page was cut from is the run's to write
  -- (split-pages.py), and a page that gives it itself was read as a piece
  -- of the page it names (figures-and-tables.lua, which does this for a
  -- page that's converted; this is the one filter of a page copied as it
  -- is).
  local own = {}
  for _, name in ipairs({ 'source-page', 'source-title', 'page-part', 'page-parent',
                          'page-parents', 'page-position' }) do
    if doc.meta[name] ~= nil then
      own[#own + 1] = name
      doc.meta[name] = nil
    end
  end
  if #own == 0 then return doc end
  local input = PANDOC_STATE.input_files[1] or '-'
  say(("[html-raw] %s: %s in the page's own metadata, which only a run's cut of a page "
    .. "sets, isn't read"):format(input:match('[^/\\]+$') or input, table.concat(own, ', ')))
  return doc
end
