--[[
players.lua

A video or a sound on a page, in one place: how a page's <video> or
<audio> is read, and how each target writes one. Not a filter itself:
html-raw.lua loads it to read, target-blocks.lua and markdown-source.lua
to write.

Pandoc has no element for either. Its Markdown reader makes
![A dot crosses the screen.](clip.mp4) an Image, which its HTML writer
writes as a <video> by the file's extension; its HTML reader gives a
page's own <video> as raw tags, which html-raw.lua drops. So a page's
<video> is read into that Image too, and goes the way a picture goes: the
run stops where the file isn't there, copies it beside the page, renames
it as it does a picture, takes its description from the alt text sidecar,
and reports one with none.

An Image has one address and no captions, so a <video> with another
<source>, or a <track>, is the Image and a Link to each file, in a Span of
class player:

    [![A dot crosses the screen.](clip.mp4)
    [English](clip.vtt){.track kind=captions srclang=en}]{.player}

which is what a Markdown target writes, and what an author can write. A
Span of that class with no video or sound first in it is the author's own.

What a page gives of a player is kept by name (KEPT), never its tag as it
was: <video onerror="..."> runs a script as <img onerror> does. Every
player has its controls, and none starts by itself, whatever its page
asked (WCAG 1.4.2, 2.2.2).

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

local M = {}

local HERE = PANDOC_SCRIPT_FILE:match('^(.*)[/\\]') or '.'

-- The extensions lib/filekinds.py knows a medium by, but captions'.
M.KINDS = {
  mp4 = 'video', m4v = 'video', mov = 'video', webm = 'video',
  mkv = 'video', ogv = 'video',
  mp3 = 'audio', m4a = 'audio', ogg = 'audio', oga = 'audio',
  opus = 'audio', wav = 'audio', flac = 'audio',
}

-- The attribute that says which of the two an Image is, where its
-- address has no extension that does (https://example.org/watch?id=3).
local SAID = 'player'

-- What's kept of a <video> or an <audio>, but for its address and its
-- description: ON is an attribute that says something by being there.
local ON = { loop = true, muted = true, playsinline = true }
local SIZE = '^%s*(%d+%.?%d*)%s*([%a%%]*)%s*$'
local KEPT = { width = SIZE, height = SIZE, poster = '%S', preload = '^%a*$' }
local WRITTEN = { 'width', 'height', 'poster', 'preload', 'loop', 'muted',
                  'playsinline' }
-- And what any element has, a picture among them.
local ANY = { 'lang', 'dir', 'style' }
-- When a video plays from and to, which its address gives after a #
-- (clip.mp4#t=10,20): the time attribute here, as an Image's address is
-- its file's name everywhere else.
local TIME = '^[%d:.,]+$'
-- A <track>'s kinds a reader is shown. "metadata" is a script's.
local TRACK_KINDS = { captions = true, subtitles = true, descriptions = true,
                      chapters = true }

M.TAGS = { video = true, audio = true, source = true, track = true }
-- The attribute an EPUB's player has its time in until build-epub.py has
-- put it after the file's name.
M.TIME_BESIDE = 'data-oer-time'

local function trimmed(text)
  return (text:gsub('%s+', ' '):gsub('^ ', ''):gsub(' $', ''))
end

local function words(text)
  local out = pandoc.Inlines({})
  for word in text:gmatch('%S+') do
    if #out > 0 then out:insert(pandoc.Space()) end
    out:insert(pandoc.Str(word))
  end
  return out
end

-- An address's scheme as a browser reads it, in lowercase, or nil:
-- target-blocks.lua's scheme_of says why.
local function scheme_of(address)
  local text = (address or ''):gsub('[\t\n\r]', ''):gsub('^[%c ]+', ''):lower()
  return text:match('^([%a][%w+.-]*):'), text
end

-- Whether an address is on another server, and whether a page may play
-- from it: the book's own file, one on a server, or one the address holds
-- whole, never another scheme, a script's among them.
local function is_remote(src)
  local scheme = scheme_of(src)
  return scheme == 'http' or scheme == 'https' or src:match('^%s*//') ~= nil
end

local function plays(src)
  if not src or not src:match('%S') then return false end
  local scheme, text = scheme_of(src)
  return scheme == nil or scheme == 'http' or scheme == 'https'
    or text:match('^data:video/') ~= nil or text:match('^data:audio/') ~= nil
end

-- The name of the file an address ends in, as a person reads it, or the
-- address's server where it names none.
local function name_of(src)
  if src:match('^%s*[Dd][Aa][Tt][Aa]:') then return 'data:' end
  local path = src:match('^([^?#]*)')
  local last = path:match('([^/]+)$')
  if is_remote(src) and not path:match('//[^/]+/.*[^/]$') then
    return path:match('//([^/]+)') or src
  end
  return ((last or src):gsub('%%(%x%x)', function(hex)
    return string.char(tonumber(hex, 16))
  end))
end

-- 'video', 'audio', or nil for an Image that's a picture.
function M.kind(img)
  local said = img.attributes[SAID]
  if said == 'video' or said == 'audio' then return said end
  local path = img.src:match('^([^?#]*)')
  if path:match('^%s*[Dd][Aa][Tt][Aa]:') then
    local _, text = scheme_of(path)
    return text:match('^data:(video)/') or text:match('^data:(audio)/')
  end
  local extension = path:match('%.(%w+)$')
  return extension and M.KINDS[extension:lower()] or nil
end

-- The Image a Span of class player plays, with the Links beside it, or
-- nil where the Span is none of a page's players.
function M.in_span(span)
  if not span.classes:includes('player') then return nil end
  local img, links = nil, pandoc.List({})
  for _, inline in ipairs(span.content) do
    if inline.t == 'Image' and img == nil then
      if not M.kind(inline) then return nil end
      img = inline
    elseif inline.t == 'Link' and img
        and (inline.classes:includes('track') or inline.classes:includes('source')) then
      links:insert(inline)
    elseif inline.t ~= 'Space' and inline.t ~= 'SoftBreak' then
      return nil
    end
  end
  if img and img.identifier == '' then img.identifier = span.identifier end
  return img, links
end

-- ---------------------------------------------------------------------
-- Reading: a page's tags to an Image, or a Span of one and its Links.
--
-- A filter is given each raw tag alone, and the list it's in after
-- (Pandoc walks a document's inlines, its lists of inlines, its blocks,
-- and its lists of blocks, in that order). So each tag is a mark in its
-- place, an empty Span or Div whose id M.mark counts, and gather makes a
-- player of the marks from an opening tag to its closing one; swept says
-- what's left, tags that never close or that a <picture> holds. The id has
-- a number of this run's own in it, so that a page can't write one: each
-- it wrote would be another player, with all the first one says.
-- ---------------------------------------------------------------------

local MARK = ('textbookimprover-player-%x-'):format(math.random(0))
local MARK_PATTERN = '^' .. (MARK:gsub('%-', '%%-')) .. '(%d+)$'
local marks, left = {}, 0
local strays = {}      -- [(tag, address or nil, closed)], what no player took

-- alone: an opening tag that closes itself, <video src="clip.mp4"/>, as
-- an EPUB's chapter may have one.
function M.mark(tag, closing, alone, attributes, block)
  marks[#marks + 1] = { tag = tag, closing = closing, alone = alone,
                        attributes = attributes }
  left = left + 1
  local attr = pandoc.Attr(MARK .. #marks)
  return block and pandoc.Div({}, attr) or pandoc.Span({}, attr)
end

local function mark_of(el)
  if (el.t ~= 'Span' and el.t ~= 'Div') or #el.content > 0 then return nil end
  local k = tonumber(el.identifier:match(MARK_PATTERN))
  return k and marks[k] or nil
end

-- The mark a block is, or that a paragraph holds and nothing else: a <p>
-- inside a <video> inside a <p> leaves the opening tag in a paragraph of
-- its own.
local function block_mark(block)
  local mark = mark_of(block)
  if mark or (block.t ~= 'Para' and block.t ~= 'Plain') then return mark end
  for _, inline in ipairs(block.content) do
    if inline.t ~= 'Space' and inline.t ~= 'SoftBreak' then
      if mark then return nil end
      mark = mark_of(inline)
      if not mark then return nil end
    end
  end
  return mark
end

local function given(mark, name)
  for _, pair in ipairs(mark.attributes) do
    if pair[1] == name then return pair[2] end
  end
  return nil
end

-- The words between the tags are for a browser that can't play a video,
-- and are what a person wrote about it, or that the browser can't: "Your
-- browser does not support the video tag." describes nothing. So are taken
-- words that name a browser, HTML5, or what an EPUB is read in (EPUB's own
-- word is a reading system), and what one can't do, in the languages most
-- often met, Polish and Russian among them; those that name a browser and
-- say something else of it are a description.
local BROWSER = { 'browser', 'navegador', 'navigateur', 'przeglądark', 'браузер', 'html5',
                  'reading system', 'reading app', 'reading device', 'e-reader', 'ereader',
                  'ebook reader', 'e-book reader', 'your device', 'your reader' }
local CANNOT = { 'support', "can't play", 'can’t play', 'cannot play', "can't display",
                 'can’t display', 'cannot display', 'unable to', 'upgrade', 'update your',
                 'soporta', 'admite', 'no puede', 'suport', 'compatib', 'compatív',
                 'en charge', 'permet pas', 'unterstütz', 'abspielen', 'wiedergeben',
                 'ondersteun', 'støt', 'mendukung', 'obsługuj', 'поддержива' }
local function describes(text)
  local lower = pandoc.text.lower(text)
  local function has(list)
    for _, word in ipairs(list) do
      if lower:find(word, 1, true) then return true end
    end
    return false
  end
  return text:match('%S') ~= nil and not (has(BROWSER) and has(CANNOT))
end

-- The player opening to its closing tag makes, middle what's between
-- them (nil where it closes itself); or nil where it has nothing to play.
local function made(opening, middle, block)
  local sources, tracks = pandoc.List({}), pandoc.List({})
  local own = given(opening, 'src')
  if plays(own) then sources:insert({ src = own }) end
  local function take(el)
    local mark = mark_of(el)
    if not mark then return nil end
    left = left - 1
    local src = given(mark, 'src')
    if plays(src) then
      if mark.tag == 'source' and not plays(own) then
        sources:insert({ src = src, type = given(mark, 'type') })
      elseif mark.tag == 'track' then
        tracks:insert({ src = src, mark = mark })
      end
    end
    return {}
  end
  local rest = (block and pandoc.Blocks(middle or {}) or pandoc.Inlines(middle or {}))
    :walk({ Span = take, Div = take })
  left = left - (middle and 2 or 1)             -- the tags themselves
  if #sources == 0 then
    strays[#strays + 1] = { opening.tag, own, true }
    return nil, rest
  end

  local said = trimmed(pandoc.utils.stringify(rest))
  local alt, title = given(opening, 'aria-label') or '', given(opening, 'title') or ''
  if not alt:match('%S') then alt, title = title, '' end
  if not alt:match('%S') then alt = describes(said) and said or '' end

  local attributes = {}
  for _, name in ipairs(ANY) do
    local value = given(opening, name)
    if value and value:match('%S') then attributes[#attributes + 1] = { name, value } end
  end
  for _, name in ipairs(WRITTEN) do
    local value = given(opening, name)
    if value and ON[name] then
      attributes[#attributes + 1] = { name, name }
    elseif value and value:match(KEPT[name]) and (name ~= 'poster' or plays(value)) then
      attributes[#attributes + 1] = { name, value }
    end
  end
  local first = sources[1]
  for _, source in ipairs(sources) do
    if not is_remote(source.src) and not source.src:match('^%s*%a[%w+.-]*:') then
      local path, after = source.src:match('^([^#]*)#(.*)$')
      if path then
        source.src = path
        local time = after:match('^t=(.*)$')
        if source == first and time and time:match(TIME) then
          attributes[#attributes + 1] = { 'time', time }
        end
      end
    end
  end
  local function typed(source)
    local mime = source.type and source.type:match('^%s*(%a+/[%w.+-]+)')
    return mime and mime:lower() or nil
  end
  if typed(first) then attributes[#attributes + 1] = { 'type', typed(first) } end
  local classes = {}
  for class in (given(opening, 'class') or ''):gmatch('%S+') do classes[#classes + 1] = class end
  local img = pandoc.Image(words(trimmed(alt)), first.src, title,
                           pandoc.Attr(given(opening, 'id') or '', classes, attributes))
  if M.kind(img) ~= opening.tag then img.attributes[SAID] = opening.tag end

  local content = pandoc.Inlines({ img })
  for k = 2, #sources do
    local type_ = typed(sources[k])
    content:insert(pandoc.Link(words(type_ or name_of(sources[k].src)), sources[k].src, '',
      pandoc.Attr('', { 'source' }, type_ and { { 'type', type_ } } or {})))
  end
  for _, track in ipairs(tracks) do
    local kind = (given(track.mark, 'kind') or 'subtitles'):lower()
    if TRACK_KINDS[kind] then
      local language = (given(track.mark, 'srclang') or ''):match('^%s*([%w-]+)%s*$')
      local label = trimmed(given(track.mark, 'label') or '')
      local attr = { { 'kind', kind } }
      if language then attr[#attr + 1] = { 'srclang', language } end
      if given(track.mark, 'default') then attr[#attr + 1] = { 'default', 'default' } end
      if label == '' then label = language or kind end
      content:insert(pandoc.Link(words(label), track.src, '',
                                 pandoc.Attr('', { 'track' }, attr)))
    end
  end
  if #content == 1 then return img end
  return pandoc.Span(content, pandoc.Attr('', { 'player' }))
end

-- list with each player's tags, and what's between them, the player; or
-- nil where it has none. A tag opened again before it closes is a tag
-- never closed, unless it closes itself.
function M.gather(list, block)
  if left == 0 then return nil end
  local read = block and block_mark or mark_of
  local ends, open = {}, nil
  local function done_with()
    if open and open.alone then ends[open.at] = open.at end
    open = nil
  end
  for i, el in ipairs(list) do
    local mark = read(el)
    if mark and (mark.tag == 'video' or mark.tag == 'audio') then
      if not mark.closing then
        done_with()
        open = { at = i, tag = mark.tag, alone = mark.alone }
      elseif open and open.tag == mark.tag then
        ends[open.at] = i
        open = nil
      end
    end
  end
  done_with()
  if next(ends) == nil then return nil end
  local out = block and pandoc.Blocks({}) or pandoc.Inlines({})
  local i = 1
  while i <= #list do
    local j = ends[i]
    if j then
      local middle = j > i and {} or nil
      for k = i + 1, j - 1 do middle[#middle + 1] = list[k] end
      local player, rest = made(read(list[i]), middle, block)
      if player then
        out:insert(block and pandoc.Plain({ player }) or player)
      else
        out:extend(rest)
      end
      i = j
    else
      out:insert(list[i])
    end
    i = i + 1
  end
  return out
end

-- doc with the marks no player took gone, and the tags no player was made
-- of since this was last asked, [(tag, address or nil, closed)], an
-- opening one each.
function M.swept(doc)
  if left > 0 then
    local function drop(el)
      local mark = mark_of(el)
      if not mark then return nil end
      if not mark.closing then strays[#strays + 1] = { mark.tag, given(mark, 'src') } end
      return {}
    end
    doc = doc:walk({ Span = drop, Div = drop })
    left = 0
  end
  local found = strays
  strays = {}
  return doc, found
end

-- ---------------------------------------------------------------------
-- Writing.
-- ---------------------------------------------------------------------

local function escape(value)
  return (value:gsub('&', '&amp;'):gsub('"', '&quot;'):gsub('<', '&lt;'):gsub('>', '&gt;'))
end

-- A file's name as the target writes it, by safe-media.lua, which runs
-- after target-blocks.lua on a page and can't reach into raw HTML. Only
-- where the run has said that it does (MEDIA_SAFE): an EPUB's files are
-- named by Pandoc.
local safe = nil
local function rename(src)
  if os.getenv('MEDIA_SAFE') == nil then return src end
  if not safe then
    safe = setmetatable({}, { __index = _G })
    assert(loadfile(pandoc.path.join({ HERE, 'safe-media.lua' }), 't', safe))()
  end
  return safe.Image(pandoc.Image({}, src)).src
end

-- What a player is written with: its Image, the Links beside it, its
-- description (none where it's only the file's name, as AsciiDoc's reader
-- gives a video it has no words for; its title where it has none, as an
-- HTML page's tag is read), and each file, in its order.
local function parts(img, links)
  local kind = M.kind(img)
  local label = trimmed(pandoc.utils.stringify(img.caption))
  if label == name_of(img.src) then label = '' end
  if label == '' then label = trimmed(img.title) end
  local sources = pandoc.List({ { src = img.src, type = img.attributes.type } })
  local tracks = pandoc.List({})
  for _, link in ipairs(links or {}) do
    if link.classes:includes('source') then
      sources:insert({ src = link.target, type = link.attributes.type })
    else
      tracks:insert(link)
    end
  end
  return kind, label, sources, tracks
end

-- The player's HTML, an EPUB's as XML has it: a name for every value, a
-- tag that holds nothing closed. held is whether the target holds its
-- files itself (an EPUB, which can hold none from another server).
function M.markup(img, links, xhtml, held)
  local kind, label, sources, tracks = parts(img, links)
  if not kind then return nil end
  local function ours(file)
    return plays(file.src) and not (held and is_remote(file.src))
  end
  sources = sources:filter(ours)
  if #sources == 0 then return nil, label end
  -- An EPUB's writer looks for a file of the whole name, #t= and all, so
  -- the time goes beside the address there, for build-epub.py to put after
  -- the name Pandoc gives the file.
  local time = img.attributes.time
  time = time and time:match(TIME) and time or nil
  local after = time and not held and '#t=' .. time or ''

  local out = {}
  local function put(name, value)
    if value == nil then return end
    if value == true then
      out[#out + 1] = xhtml and (' %s="%s"'):format(name, name) or ' ' .. name
    else
      out[#out + 1] = (' %s="%s"'):format(name, escape(value))
    end
  end
  local close = xhtml and ' />' or '>'
  out[#out + 1] = '<' .. kind
  put('controls', true)
  -- A width is a whole number of pixels, and nothing else; any other is a
  -- style's, as Pandoc writes a picture's.
  local style = {}
  local function sized(name, value)
    local number, unit = value:match(SIZE)
    if unit == '' or unit:lower() == 'px' then
      put(name, tostring(math.floor(tonumber(number) + 0.5)))
    else
      style[#style + 1] = ('%s: %s%s'):format(name, number, unit)
    end
  end
  if img.identifier ~= '' then put('id', img.identifier) end
  if #img.classes > 0 then put('class', table.concat(img.classes, ' ')) end
  if label ~= '' then put('aria-label', label) end
  if img.title ~= '' then put('title', img.title) end
  for _, name in ipairs(ANY) do
    local value = img.attributes[name]
    if value and name == 'style' then
      style[1] = value:gsub('[;%s]+$', '')
    elseif value then
      put(name, value)
      if xhtml and name == 'lang' then put('xml:lang', value) end
    end
  end
  for _, name in ipairs(WRITTEN) do
    local value = img.attributes[name]
    if value ~= nil and (kind == 'video' or name == 'loop' or name == 'preload') then
      if ON[name] then
        put(name, true)
      elseif value:match(KEPT[name]) and (name ~= 'poster'
          or plays(value) and not (held and is_remote(value))) then
        if name == 'poster' then put(name, rename(value))
        elseif KEPT[name] == SIZE then sized(name, value)
        else put(name, value) end
      end
    end
  end
  if #style > 0 then put('style', table.concat(style, '; ')) end
  if #sources == 1 then
    put('src', rename(sources[1].src) .. after)
    if held then put(M.TIME_BESIDE, time) end
    out[#out + 1] = '>'
  else
    out[#out + 1] = '>'
    for _, source in ipairs(sources) do
      out[#out + 1] = '<source'
      put('src', rename(source.src) .. after)
      if held then put(M.TIME_BESIDE, time) end
      if source.type and source.type:match('^%a+/[%w.+-]+$') then put('type', source.type) end
      out[#out + 1] = close
    end
  end
  for _, link in ipairs(tracks) do
    local track = link.attributes.kind or 'captions'
    if ours({ src = link.target }) and TRACK_KINDS[track] then
      out[#out + 1] = '<track'
      put('kind', track)
      put('src', rename(link.target))
      local language = link.attributes.srclang
      if language and language:match('^[%w-]+$') then put('srclang', language) end
      local name = trimmed(pandoc.utils.stringify(link.content))
      if name ~= '' then put('label', name) end
      if link.attributes.default then put('default', true) end
      out[#out + 1] = close
    end
  end
  -- For a browser that plays none of it: the file, on a page, and the
  -- description alone in an EPUB, whose links lead to its own pages, and
  -- where the page holds the file itself.
  local shown = escape(label ~= '' and label or name_of(sources[1].src))
  if held or sources[1].src:match('^%s*[Dd][Aa][Tt][Aa]:') then
    out[#out + 1] = shown
  else
    out[#out + 1] = ('<a href="%s">%s</a>'):format(escape(rename(sources[1].src)), shown)
  end
  out[#out + 1] = '</' .. kind .. '>'
  return table.concat(out), label
end

-- The word before a description where nothing plays, media.video_label and
-- media.audio_label, so that a reader knows what the words describe; a
-- description that opens with the word itself ("Video of a dot") has it
-- already.
local LABELS = { video = os.getenv('MEDIA_VIDEO_LABEL') or 'Video:',
                 audio = os.getenv('MEDIA_AUDIO_LABEL') or 'Audio:' }
function M.labeled(kind, inlines)
  local label = trimmed(LABELS[kind] or '')
  local word = pandoc.text.lower((label:gsub('[%s%p]+$', '')))
  local said = pandoc.text.lower(trimmed(pandoc.utils.stringify(inlines)))
  if label == '' or word ~= '' and said:sub(1, #word) == word
      and not said:sub(#word + 1, #word + 1):match('[%w\128-\255]') then
    return inlines
  end
  local out = words(label)
  out:insert(pandoc.Space())
  out:extend(inlines)
  return out
end

-- What stands for a player where nothing plays, in a PDF, a Word file, or
-- a PowerPoint file, and in an EPUB for one on another server: its
-- description after its label, a link to it where it has an address of its
-- own, under the player's id, for the links to it. And the description
-- alone, as text. The description's own words where that's what it's
-- called by (parts), and not where it's the file's name beside a title.
function M.stand_in(img, links)
  local kind, label, sources = parts(img, links)
  local described = label ~= '' and label == trimmed(pandoc.utils.stringify(img.caption))
  local text = M.labeled(kind, described and img.caption
    or words(label ~= '' and label or name_of(img.src)))
  for _, source in ipairs(sources) do
    if is_remote(source.src) and plays(source.src) then
      text = pandoc.Inlines({ pandoc.Link(words(pandoc.utils.stringify(text)), source.src) })
      break
    end
  end
  if img.identifier ~= '' then
    text = pandoc.Inlines({ pandoc.Span(text, pandoc.Attr(img.identifier)) })
  end
  return text, label
end

-- The picture lib/pptxmedia.py gives a video or a sound a PowerPoint file
-- will play, to be laid out in its place: an Image of it with the
-- medium's description, which medium it stands for, and its file's name;
-- or nil. By attributes whose names end in a word made for the run, so
-- that a page can't give one, and with it a picture of any file.
local KEY = os.getenv('DECK_MEDIA_KEY')
local function marked(img, what)
  return KEY and KEY ~= '' and img.attributes['oer-' .. what .. '-' .. KEY] or nil
end
function M.still(img)
  local still = marked(img, 'still')
  if not still then return nil end
  local shown = pandoc.Image(img.caption, still, img.title, pandoc.Attr(img.identifier))
  for _, what in ipairs({ 'medium', 'name' }) do
    shown.attributes['oer-' .. what .. '-' .. KEY] = marked(img, what)
  end
  return shown
end

-- Which medium an Image M.still made stands for, video-1 or audio-2, or
-- nil; and what's written where it can't be a picture, as M.stand_in's.
function M.medium(img)
  local medium = marked(img, 'medium')
  if not medium then return nil end
  local text = #img.caption > 0 and img.caption or words(marked(img, 'name') or '')
  return medium, M.labeled(medium:match('^%a+'), text)
end

M.name_of = name_of

return M
