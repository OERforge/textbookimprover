-- target-blocks.lua -- a passage for some editions, and the title block
-- switch. Runs at render time, once per target, with TARGET_NAME set to
-- the target's name and TITLE_BLOCK to "on" or "off", and
-- TARGET_AUDIENCE to the readers of the edition the target builds
-- (lib/editions.py), unset for a target that builds none.
--
-- A Div or Span with a targets attribute names the targets it is for:
--   ::: {targets="epub print"}   kept for epub and print, dropped elsewhere
--   ::: {targets="!epub"}        kept for every target but epub
-- A kept passage is unwrapped; the attribute never reaches the output.
--
-- A Div or Span with an audience attribute names the readers it is for,
-- as a page's audience in the book's contents does:
--   ::: {audience="instructors"}
-- An edition keeps it where its audience shares a reader with the
-- edition's, unwrapped, and drops it elsewhere. A target that builds no
-- edition keeps it: unwrapped, or for a Markdown or AsciiDoc target,
-- whose files are sources again, as it is, attribute and all, so that it
-- reads back to the passage. convert.py has stopped the run where an
-- audience isn't learners, instructors, or mentors.
--
-- A Markdown or AsciiDoc target's file ends with the footer setting, in
-- a div of class oer-footer (FOOTER_JSON, which convert.py sets).
--
-- A page's language, page-language in its metadata, is its lang in every
-- writer but those two, whose lang convert.py has set already.
--
-- A Div or Span with class embed is an <iframe> html-source.lua read,
-- its attributes the frame's and its content a link to what it framed.
-- An HTML writer gets the <iframe> back, and the link after it too where
-- --active-content strip held the frame's allow (class allow-held); every
-- other writer gets the link, since an EPUB reading system can't be relied
-- on to load a remote frame and a printed page can't at all. The Markdown writer is the
-- exception: it keeps the Div, attributes and all, so a Markdown source
-- holds the decision and reads back to it.
--
-- A video or a sound, an Image by its file's extension or a Span of class
-- player, is a player on a page, in a reveal.js presentation, and in an
-- EPUB, and its description in every other target but Markdown's and
-- AsciiDoc's, a link where it's on another server (players.lua). Handed to
-- LaTeX as a picture, one stopped a PDF.
--
-- A formula whose TeX opens with \displaystyle is in display style in the
-- MathML of a page, an EPUB, and a deck's reveal.js presentation too, but
-- in a heading, whose text the writer reads.
--
-- A formula in a picture's description is its text there, for every writer
-- but Markdown's: the writers make the description the picture's alt text,
-- and gave a formula its TeX in it.
--
-- A note in a link's text goes after the link, for every writer but
-- those two: a page's note in a link was an anchor in an anchor. And two
-- notes in a row get a comma between their marks, "1,2", not "12".
--
-- A code block on a page or in an EPUB takes keyboard focus, so it can be
-- scrolled by the keys when it scrolls.
--
-- A div that opens with a heading styled in its own right stays the div,
-- on a page and in an EPUB, its style its own: the writers made it the
-- heading's section with the heading's style in place of its own.
--
-- An attribute in a namespace, which an XHTML source may give a word
-- (ssml:ph, epub:type), isn't written on a page, whose HTML has none.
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

-- What a target loses in the writing, for the run's fidelity report
-- (fidelity.csv): convert.py names a file in FIDELITY_FOUND, and each
-- change below that loses something is a row there, its kind and a
-- detail, separated by a tab.
local FIDELITY_FILE = os.getenv('FIDELITY_FOUND')
local function lost(kind, detail)
  if not FIDELITY_FILE or FIDELITY_FILE == '' then return end
  local fh = io.open(FIDELITY_FILE, 'a')
  if fh then
    fh:write(kind .. '\t' .. (tostring(detail or ''):gsub('[\t\n]', ' ')) .. '\n')
    fh:close()
  end
end

local TARGET = os.getenv('TARGET_NAME') or ''
-- The edition's readers, or nil for a target that builds no edition.
local AUDIENCE = nil
do
  local given = os.getenv('TARGET_AUDIENCE')
  if given and given ~= '' then
    AUDIENCE = {}
    for word in given:gmatch('[^%s,]+') do AUDIENCE[word] = true end
  end
end
local TITLE_BLOCK = (os.getenv('TITLE_BLOCK') or 'on') ~= 'off'
local TITLE_WRITER = os.getenv('TITLE_WRITER') or ''
-- convert.py's LANGUAGE_KEY, and the writers whose files are sources again.
local LANGUAGE_KEY = 'page-language'
local SOURCE_WRITERS = { markdown = true, asciidoc = true }

local function wanted(spec)
  -- Names keep; "!name" excludes. A list of only exclusions keeps by
  -- default; a list with any plain name keeps only those.
  local keep, any_plain = nil, false
  for word in spec:gmatch('%S+') do
    if word:sub(1, 1) == '!' then
      if word:sub(2) == TARGET then return false end
    else
      any_plain = true
      if word == TARGET then keep = true end
    end
  end
  if any_plain then return keep == true end
  return true
end

-- A video or a sound as the target plays it, or its description where it
-- plays none (players.lua). Each player's label is kept by its markup, for
-- hidden_caption to compare a figure's caption with, as the writer does a
-- picture's alt text.
local players = dofile(pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE),
                                          'players.lua' }))
local player_labels = {}
local ON_PAGE = FORMAT:match('html') ~= nil or FORMAT == 'revealjs'
local IN_EPUB = FORMAT:match('epub') ~= nil

-- What a player is in this target, or nil where the Image is a picture;
-- and where nothing plays here, the description it has in its place.
local function played(img, links)
  if not players.kind(img) then return nil end
  if ON_PAGE or IN_EPUB then
    local markup, label = players.markup(img, links, IN_EPUB, IN_EPUB)
    if markup then
      player_labels[markup] = label
      return pandoc.Inlines({ pandoc.RawInline('html', markup) })
    end
  end
  -- In a PowerPoint file that will play it, the picture shown before it
  -- does, for lib/pptxtarget.py to put it behind.
  local still = FORMAT == 'pptx' and players.still(img)
  if still then return pandoc.Inlines({ still }) end
  local text, label = players.stand_in(img, links)
  lost('medium', label ~= '' and label or players.name_of(img.src))
  return text, label
end

-- A figure that holds a player and nothing else, where the target plays
-- none: its description, and its caption where that says something else.
-- A figure of words alone is one a PDF's reader has nothing to look at in.
local function player_figure(fig, img, links)
  local text, described = played(img, links)
  if text == nil then return nil end
  if described == nil then
    fig.content = { pandoc.Plain(text) }
    return fig
  end
  local blocks = pandoc.Blocks({ pandoc.Para(text) })
  if described ~= pandoc.utils.stringify(fig.caption.long) then
    blocks:extend(fig.caption.long)
  end
  blocks = blocks:map(function(block)
    return block.t == 'Plain' and pandoc.Para(block.content) or block
  end)
  if fig.identifier == '' then return blocks end
  return pandoc.Div(blocks, pandoc.Attr(fig.identifier))
end

local function lone_player(blocks)
  if #blocks ~= 1 or (blocks[1].t ~= 'Plain' and blocks[1].t ~= 'Para')
      or #blocks[1].content ~= 1 then
    return nil
  end
  local only = blocks[1].content[1]
  if only.t == 'Image' then return players.kind(only) and only or nil, {} end
  if only.t == 'Span' then return players.in_span(only) end
  return nil
end

local with_players = {}
if not SOURCE_WRITERS[FORMAT] then
  with_players = {
    traverse = 'topdown',
    Figure = function(fig)
      local img, links = lone_player(fig.content)
      if not img then return nil end
      return player_figure(fig, img, links), false
    end,
    Span = function(span)
      local img, links = players.in_span(span)
      if not img then return nil end
      return played(img, links), false
    end,
    Image = function(img)
      local text = played(img, {})
      if text then return text, false end
    end,
  }
end

-- An image on another server can't be in an EPUB: the package holds its
-- images, and a reading system won't fetch one (epubcheck: RSC-007). So
-- for an EPUB it's a link to the image, named by its alt text; every
-- other writer keeps the image. The same decision as for a frame. Each
-- link so made is kept by its address and its text, for hidden_caption
-- to tell it from an author's link in a figure.
local remote_links = {}
local function remote_image(img)
  if not FORMAT:match('epub') then return nil end
  if not (img.src:match('^%a[%w+.-]*://') or img.src:match('^//')) then
    return nil
  end
  local text = pandoc.utils.stringify(img.caption)
  if text == '' then
    text = 'Image at ' .. (img.src:match('^%a*:?//([^/?#]+)') or img.src)
  end
  lost('remote-image', img.src)
  remote_links[img.src .. '\0' .. text] = true
  return pandoc.Link(text, img.src)
end

-- A link to a local file that isn't a page -- the PDF or Word file a
-- course page offers -- can't be in an EPUB either: a reading system
-- follows links only among the book's own content documents, so the
-- file would be a dead link (epubcheck: RSC-007) or, packaged, a
-- hyperlink to a resource outside the spine. Its text stays, so the
-- sentence still reads, marked with the file it named, which the output
-- check reports. So for a page the EPUB doesn't hold: a link to one it
-- does is a place in the book by now (bookassembly.prefix_ids), and what's
-- left names the publisher's own contents page, which an EPUB's unpacker
-- leaves out, a page in the pass-through folder, or one that isn't there.
local function local_file_link(link)
  if not FORMAT:match('epub') then return nil end
  local target = link.target
  if target:match('^%a[%w+.-]*:') or target:match('^//')
      or target:match('^#') then
    return nil
  end
  local path = target:match('^([^#?]*)')
  if path == '' or not path:match('%.%w+$') then return nil end
  -- Named as a person reads it, not percent-encoded.
  local name = path:gsub('%%(%x%x)', function(hex)
    return string.char(tonumber(hex, 16))
  end)
  lost('file-link', name)
  return pandoc.Span(link.content,
    pandoc.Attr('', { 'file-link' }, { { 'data-file', name } }))
end

-- A note in a link's text goes after the link, the notes in the order the
-- link held them. An HTML writer writes a note's mark as a link of its
-- own, inside the link's, an anchor in an anchor, which HTML doesn't allow
-- (Pandoc writes [x[^1]](u) so, Writers/HTML.hs, 3.12.1), and LaTeX's
-- tagging set the mark, a link, and the note's text inside the link's
-- structure element, the note read as part of the link. Once a span or a
-- div meant for another target is gone (resolve), with any note in it.
-- Not for a source writer, Markdown's or AsciiDoc's, whose file keeps what
-- the author wrote. A link whose text was its note alone is gone already,
-- the note kept (figures-and-tables.lua's Link).
local function notes_after(link)
  if SOURCE_WRITERS[FORMAT] then return nil end
  local notes = pandoc.List()
  local content = link.content:walk({
    Note = function(note)
      notes:insert(note)
      return {}
    end,
  })
  if #notes == 0 then return nil end
  link.content = content
  local out = pandoc.Inlines({ link })
  out:extend(notes)
  return out
end

-- Two notes in a row get a comma between their marks, set as the marks
-- are, "1,2", where they read as one number, "12": several notes in one
-- link's text, which notes_after puts in a row after it, and two an
-- author wrote together. LaTeX's footmisc package sets them so with its
-- multiple option. Not for a source writer, whose file keeps what the
-- author wrote. A space between two notes keeps their marks apart
-- already. In the body's text, a paragraph's, a line block's, a table's
-- cell's, a definition's, a term's, what a figure holds, the comma is
-- text. A heading's and a caption's words are a title, a contents entry,
-- a bookmark, or a list of figures' entry too, where the notes are taken
-- out and a comma there would stay ("Sets,"; a review), so between their
-- notes the comma is a mark that sets nothing where the notes are gone
-- (note_comma): for an HTML writer, an empty span of class note-comma,
-- whose comma page.css draws only right after a note's mark; for LaTeX,
-- the comma in a span with an id, which Pandoc's writer leaves out of a
-- heading's contents entry, running head, and bookmark (removeInvalidInline,
-- Writers/LaTeX.hs, with notes and images), and a caption's span without
-- one, which pdf-target.lua leaves out of the caption the list of figures
-- or tables takes. No other writer gets one: a Word file's contents copies
-- a heading's words, a comma and all. Nor in a picture's description,
-- which isn't text with marks. And not in a term for LaTeX, where
-- pdf-target.lua's term_notes moves a term's notes to the head of its
-- definition, a comma between them, so none stays behind in the term.
local NOTE_HOLDERS = { Emph = true, Strong = true, Underline = true, Strikeout = true,
                       SmallCaps = true, Superscript = true, Subscript = true, Span = true,
                       Quoted = true }
local TERMS_MOVED = { latex = true, beamer = true }

local LATEX_COMMA = '\\textsuperscript{,}'
local headed_commas = 0

-- The mark between two notes in a heading (heading true) or a caption,
-- for the writer, or nil where it gets none.
local function note_comma(heading)
  if FORMAT:match('html') or FORMAT:match('epub') then
    return pandoc.Span({}, pandoc.Attr('', { 'note-comma' }))
  elseif FORMAT == 'latex' then
    local id = ''
    if heading then
      headed_commas = headed_commas + 1
      id = 'oer-note-comma-' .. headed_commas
    end
    return pandoc.Span({ pandoc.RawInline('latex', LATEX_COMMA) },
                       pandoc.Attr(id, { 'note-comma' }))
  end
  return nil
end

-- inlines with a comma between each two notes in a row, as text, or, where
-- comma is given, as what it returns; nil where nothing changed.
local function comma_notes(inlines, comma)
  local out, changed = pandoc.Inlines({}), false
  for i, inline in ipairs(inlines) do
    if inline.t == 'Note' and i > 1 and inlines[i - 1].t == 'Note' then
      local mark = comma and comma() or pandoc.Superscript({ pandoc.Str(',') })
      if mark then
        out:insert(mark)
        changed = true
      end
    elseif NOTE_HOLDERS[inline.t] then
      local inner = comma_notes(inline.content, comma)
      if inner then
        inline.content = inner
        changed = true
      end
    end
    out:insert(inline)
  end
  if changed then return out end
  return nil
end

local separate_notes = {}
if not SOURCE_WRITERS[FORMAT] then
  local function text(block)
    local content = comma_notes(block.content)
    if content then
      block.content = content
      return block
    end
  end
  local function lines(block)
    local content, changed = pandoc.List({}), false
    for _, line in ipairs(block.content) do
      local separated = comma_notes(line)
      changed = changed or separated ~= nil
      content:insert(separated or line)
    end
    if changed then
      block.content = content
      return block
    end
  end
  -- A table's cells, each as the body is, its caption as a caption is;
  -- each part read, changed, and assigned back, as a table's head and
  -- bodies are copies when read (PANDOC-NOTES).
  local function in_rows(rows)
    for _, row in ipairs(rows) do
      local cells = row.cells
      for _, cell in ipairs(cells) do
        cell.contents = cell.contents:walk(separate_notes)
      end
      row.cells = cells
    end
    return rows
  end
  -- A caption's blocks with a mark between each two notes in a row.
  local function in_caption(caption)
    local caption_comma = function() return note_comma(false) end
    local long = pandoc.Blocks(caption.long):walk({
      Para = function(block) block.content = comma_notes(block.content, caption_comma)
        or block.content return block end,
      Plain = function(block) block.content = comma_notes(block.content, caption_comma)
        or block.content return block end,
    })
    caption.long = long
    return caption
  end
  separate_notes = {
    traverse = 'topdown',
    Header = function(header)
      local content = comma_notes(header.content, function() return note_comma(true) end)
      if content then header.content = content end
      return header, false
    end,
    Figure = function(fig)
      fig.content = fig.content:walk(separate_notes)
      fig.caption = in_caption(fig.caption)
      return fig, false
    end,
    Table = function(tbl)
      tbl.caption = in_caption(tbl.caption)
      local head, bodies, foot = tbl.head, tbl.bodies, tbl.foot
      head.rows = in_rows(head.rows)
      for _, body in ipairs(bodies) do
        body.head = in_rows(body.head)
        body.body = in_rows(body.body)
      end
      foot.rows = in_rows(foot.rows)
      tbl.head, tbl.bodies, tbl.foot = head, bodies, foot
      return tbl, false
    end,
    DefinitionList = function(list)
      local items = pandoc.List({})
      for _, item in ipairs(list.content) do
        local term = item[1]
        if not TERMS_MOVED[FORMAT] then
          term = comma_notes(term) or term
        end
        local definitions = pandoc.List({})
        for _, blocks in ipairs(item[2]) do
          definitions:insert(pandoc.Blocks(blocks):walk(separate_notes))
        end
        items:insert({ term, definitions })
      end
      list.content = items
      return list, false
    end,
    Para = text,
    Plain = text,
    LineBlock = lines,
  }
end

local function escape(value)
  return (value:gsub('&', '&amp;'):gsub('"', '&quot;'):gsub('<', '&lt;'))
end

-- What a frame's <iframe> is written with of what its source gave it:
-- no event handler (on...), whose value is a script, no srcdoc, which is
-- a whole page of its own, no data- attribute, which reveal.js reads as
-- an address to load (data-src) or as leave to start a video by itself
-- (data-autoplay), and no name HTML wouldn't read as one attribute. Its
-- address is an https: one, or one with no scheme (the
-- book's own); a frame with another (javascript:, data:, http:) isn't
-- written, only its link's text, since the page it shows would run in the
-- book's. A browser reads an attribute's name whatever its letters' case,
-- and where a tag gives one name twice it keeps the first: so the address
-- is the first src however it's written (frame_src), and each name is
-- written once, in lowercase. A frame with SRC="javascript:..." before its
-- src was written with both, and a browser took the first.
local function frame_attribute(name)
  local lower = name:lower()
  return name:match('^[%a_][%w_.:-]*$') ~= nil and not lower:match('^on')
    and lower ~= 'srcdoc' and not lower:match('^data%-')
end

local function frame_src(el)
  for _, pair in ipairs(el.attributes) do
    if pair[1]:lower() == 'src' then return pair[2] end
  end
  return nil
end

-- An address's scheme as a browser reads it, lowercased, or nil, and the
-- address so read: the URL standard takes out every tab and line break,
-- and any control character or space at the start, before it reads the
-- scheme, so "java\tscript:" is javascript:. A DEL at the start, which it
-- keeps, is taken out too, reading more addresses as having a scheme.
local function scheme_of(address)
  local text = (address or ''):gsub('[\t\n\r]', ''):gsub('^[%c ]+', ''):lower()
  return text:match('^([%a][%w+.-]*):'), text
end

local function frame_address(src)
  local scheme = scheme_of(src)
  return src ~= nil and src:match('%S') ~= nil
    and (scheme == nil or scheme == 'https')
end

-- Whether an address runs a script (javascript:, vbscript:, livescript:)
-- or is a page or a drawing made of its own text (data: as HTML, XHTML,
-- or SVG), the schemes lib/activecontent.py reports: a frame's so
-- addressed is its link's text in a Word file and an EPUB, as in a page.
local SCRIPT_SCHEMES = { javascript = true, vbscript = true, livescript = true }
local SCRIPT_DATA = { 'text/html', 'application/xhtml', 'image/svg+xml' }

local function script_address(address)
  local scheme, text = scheme_of(address)
  if scheme == nil then return false end
  if SCRIPT_SCHEMES[scheme] then return true end
  if scheme ~= 'data' then return false end
  local kind = text:match('^data:%s*([^;,]*)') or ''
  for _, one in ipairs(SCRIPT_DATA) do
    if kind:sub(1, #one) == one then return true end
  end
  return false
end

-- Whether a frame shows a video of one of the two sites whose embed code
-- a book is likeliest to have, by its address's server: its link has a
-- video's label where the frame isn't shown.
local VIDEO_SITES = { 'youtube.com', 'youtube-nocookie.com', 'youtu.be', 'vimeo.com' }
local function video_frame(src)
  local _, address = scheme_of(src)
  local host = address:match('^%a*:?//([^/?#:]+)')
  if host == nil then return false end
  for _, site in ipairs(VIDEO_SITES) do
    if host == site or host:sub(-#site - 1) == '.' .. site then return true end
  end
  return false
end

local function embed(el, block)
  -- A source target keeps the frame, for its own filter to write.
  if FORMAT:match('markdown') or FORMAT:match('asciidoc') then return nil end
  if not ON_PAGE or IN_EPUB then
    lost('frame', el.attributes['title'] or frame_src(el) or '')
    local is_video = video_frame(frame_src(el))
    return el.content:walk({ Link = function(link)
      if is_video then link.content = players.labeled('video', link.content) end
      return script_address(link.target) and link.content or link
    end })
  end
  if not frame_address(frame_src(el)) then
    lost('frame', el.attributes['title'] or '')
    return el.content:walk({ Link = function(link) return link.content end })
  end
  -- In a presentation the address is reveal.js's to load, when the frame's
  -- slide is shown, and to take away when it's left, which stops a video
  -- there: one in src plays on behind the slides after it, but for the
  -- address reveal.js knows to pause (youtube.com's, not
  -- youtube-nocookie.com's), and every slide's is loaded at once.
  local parts, written = { '<iframe' }, {}
  for _, pair in ipairs(el.attributes) do
    local name = pair[1]:lower()
    if frame_attribute(name) and not written[name] then
      written[name] = true
      if FORMAT == 'revealjs' and name == 'src' then name = 'data-src' end
      parts[#parts + 1] = (' %s="%s"'):format(name, escape(pair[2]))
    end
  end
  local markup = table.concat(parts) .. '></iframe>'
  -- A frame whose allow --active-content strip held (lib/activecontent.py's
  -- HELD_CLASS) keeps its link after it, as the EPUB has in its place: an
  -- activity that wanted the camera or the microphone works at its own
  -- address, where the browser asks in that site's name.
  local held = el.classes:includes('allow-held')
  if block then
    local frame = pandoc.RawBlock('html', markup)
    if not held then return frame end
    local blocks = pandoc.Blocks({ frame })
    blocks:extend(el.content)
    return blocks
  end
  local frame = pandoc.RawInline('html', markup)
  if not held then return frame end
  local inlines = pandoc.Inlines({ frame, pandoc.Space() })
  inlines:extend(el.content)
  return inlines
end

-- An mtable's empty last row, which texmath writes as an empty line before
-- the matrix's end (PANDOC-NOTES), as OpenStax places an evaluation bar's
-- limits and a synthetic division's divisor: from Pandoc 3.15, texmath's
-- reader makes no row of a last row that's empty or holds only {}, as
-- LaTeX makes none of a \\ before a matrix's end (though LaTeX makes one
-- of {}), so every target lost the row, a page's and an EPUB's MathML, a
-- Word file's equation, and a Markdown or AsciiDoc target read again, the
-- bar's lower limit out of its place. The empty line is {}{}, which texmath
-- 3.14 and 3.15 and LaTeX each set as the row, before the target's writer
-- reads it; markdown-source.lua and pdf-target.lua write it as {} for
-- 3.14, which reads that as the row, and find no empty line here.
local EMPTY_LAST_ROW = PANDOC_VERSION >= { 3, 15 }
local function empty_last_row(math_)
  if not EMPTY_LAST_ROW then return nil end
  local text, n = math_.text:gsub('\n%s*\n(%s*\\end%s*{)', '\n{}{}\n%1')
  if n == 0 then return nil end
  return pandoc.Math(math_.mathtype, text)
end

-- A formula in display style, its TeX opening with \displaystyle (as
-- html-source.lua makes a formula a page marks so): for a page, an EPUB, or
-- a reveal.js presentation, each written with MathML, its MathML in an
-- <mstyle displaystyle="true">, which texmath's writer doesn't write,
-- reading TeX's \displaystyle as nothing, and laid out as texmath lays out
-- a display, a sum's limits under and over it and a limit's under it, as
-- TeX's display style sets them, where in a formula in text it sets them
-- as scripts; in the line still (display="inline"). The rest is written as
-- the page's writer writes a formula, its TeX, \displaystyle and all, its
-- annotation, which the HTML reader reads in its place: a page read again
-- has the formula it was written from.
local DISPLAYED = '^%s*\\displaystyle%f[^%a]'
local function display_style(math_)
  if math_.mathtype ~= 'InlineMath' or not math_.text:match(DISPLAYED) then
    return nil
  end
  -- Silenced: a formula texmath can't read is warned of by the page's
  -- writer, which writes it as it would have; warned of here, it was twice.
  local _, written = pandoc.log.silence(pandoc.write,
    pandoc.Pandoc({ pandoc.Plain({ pandoc.Math('DisplayMath', math_.text) }) }), 'html5',
    { html_math_method = 'mathml', prefer_ascii = PANDOC_WRITER_OPTIONS.prefer_ascii })
  local open, body, annotation = written:match(
    '^%s*(<math[^>]*>%s*<semantics>)(.-)(<annotation encoding="application/x%-tex">.*</math>)%s*$')
  if not open or not open:find('display="block"', 1, true) then return nil end
  return pandoc.RawInline('html', open:gsub('display="block"', 'display="inline"', 1)
    .. '<mstyle displaystyle="true">' .. body .. '</mstyle>' .. annotation)
end

-- A formula in a picture's description as its text there, "A square of
-- side x²" for ![A square of side $x^2$](sq.png), as a title has it
-- (math-text.lua's title_text). The writers make the description text for
-- the picture's alt text, a page's, an EPUB's, and a reveal.js
-- presentation's alt, a PDF's /Alt, a Word file's and a PowerPoint file's
-- description, and AsciiDoc's alt, a formula its TeX there ("x^2", as
-- Pandoc's stringify gives it), which a screen reader read as written; a
-- link the EPUB makes of an image on another server is named so too
-- (remote_image). Not for Markdown, whose writer keeps the formula, the
-- description being a figure's caption too where they're the same, and
-- read again; AsciiDoc's alt and a Word file's description hold text alone,
-- and reading the file again finds the text, a loss (alt-formula).
--
-- Pandoc's HTML writer hides a figure's caption from a screen reader where
-- it says what the figure's one picture's alt text says, comparing the
-- caption's text, its notes left out, with the alt text (captionIsAlt,
-- Writers/HTML.hs, 3.9 to 3.13), as a Markdown figure's image,
-- ![caption](file), has its caption for alt text. With the formula's text
-- in the alt text and its TeX in the caption's, the writer would show the
-- caption to a screen reader beside the alt text, the words said twice, so
-- the caption's words are hidden in a span (aria-hidden) where, each
-- formula its text, they're the alt text's; and so beside the link an EPUB
-- makes of a picture on another server, named by its alt text, beside
-- which the writer hides no caption, a formula in it or not
-- (hidden_captions, once the link is made). A note's mark is a link, which
-- a screen reader can't reach hidden (axe-core's aria-hidden-focus), and
-- the writer hid a caption with one whole, its marks too: so in a caption
-- with a note only the words are hidden, each run of them in a span of its
-- own, and each mark is left to be read after the alt text, a link to its
-- note, a formula in the caption or not (hidden_words). A caption with an
-- author's link is shown whole, its words said twice, since its words are
-- the link's too and a link can't be reached hidden: the writer hid one
-- with no formula, the link with it.
local mathtext = dofile(pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE),
                                           'math-text.lua' }))
local owncolors = dofile(pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE),
                                            'own-colors.lua' }))

local function holds(content, kinds)
  local found = false
  local walker = {
    Inline = function(inline)
      if kinds[inline.t] then found = true end
    end,
  }
  if pandoc.utils.type(content) == 'Blocks' then content:walk(walker)
  else pandoc.Inlines(content):walk(walker) end
  return found
end

local FORMULA = { Math = true }
local NOTE = { Note = true }
local LINK = { Link = true }

local function formula_alts(doc)
  if FORMAT == 'markdown' then return nil end
  doc.blocks = doc.blocks:walk({
    Image = function(img)
      if not holds(img.caption, FORMULA) then return nil end
      img.caption = mathtext.texted(img.caption)
      if FORMAT == 'asciidoc' or FORMAT == 'docx' then
        lost('alt-formula', pandoc.utils.stringify(img.caption))
      end
      return img
    end,
  })
  return doc
end

-- A caption's words, each run of them in a span hidden from a screen
-- reader, and its notes not, so that each mark, a link to its note, is
-- read after the alt text; a note in emphasis, or in anything else of the
-- caption's that holds words, is left so too, the words around it hidden.
local function hidden_words(inlines)
  local out, run = pandoc.Inlines({}), pandoc.Inlines({})
  local function close()
    if #run > 0 then
      out:insert(pandoc.Span(run, pandoc.Attr('', {}, { { 'aria-hidden', 'true' } })))
    end
    run = pandoc.Inlines({})
  end
  for _, inline in ipairs(inlines) do
    if inline.t == 'Note' then
      close()
      out:insert(inline)
    elseif pandoc.utils.type(inline.content) == 'Inlines' and holds(inline.content, NOTE) then
      close()
      inline.content = hidden_words(inline.content)
      out:insert(inline)
    else
      run:insert(inline)
    end
  end
  close()
  return out
end

local function hidden_caption(fig)
  local body = fig.content
  if #body ~= 1 or body[1].t ~= 'Plain' or #body[1].content ~= 1 then return nil end
  local only, caption, alt = body[1].content[1], fig.caption, nil
  local noted, linked = holds(caption.long, NOTE), holds(caption.long, LINK)
  if only.t == 'Image' then
    if noted or linked then
      -- The writer compares the caption with the picture's alt attribute
      -- where it has one, and else with its description.
      alt = only.attributes.alt or pandoc.utils.stringify(only.caption)
    elseif only.attributes.alt ~= nil or not holds(caption.long, FORMULA) then
      -- A caption with no formula, no note, and no link the writer hides
      -- itself; beside a picture with an alt attribute, it compares the
      -- caption with that.
      return nil
    else
      alt = pandoc.utils.stringify(only.caption)
    end
  elseif only.t == 'Link'
      and remote_links[only.target .. '\0' .. pandoc.utils.stringify(only.content)] then
    -- An EPUB's link for a picture on another server, named by its alt
    -- text, beside which the writer hides no caption, a formula in it or
    -- not, as it would beside the picture.
    alt = pandoc.utils.stringify(only.content)
  elseif only.t == 'RawInline' and player_labels[only.text] then
    -- A player, whose label a screen reader reads as a picture's alt text.
    alt = player_labels[only.text]
  else
    return nil
  end
  if pandoc.utils.stringify(mathtext.texted(caption.long)) ~= alt then return nil end
  if linked then
    -- Shown whole, beside the picture as beside an EPUB's link, which the
    -- writer hides no caption beside: an empty string beside the picture,
    -- which it writes as nothing, keeps it from comparing (captionIsAlt).
    if only.t ~= 'Image' then return nil end
    body[1].content:insert(pandoc.Str(''))
    fig.content = body
    return fig
  end
  for _, block in ipairs(caption.long) do
    if block.t ~= 'Plain' and block.t ~= 'Para' then return nil end
  end
  caption.long = caption.long:map(function(block)
    block.content = hidden_words(block.content)
    return block
  end)
  fig.caption = caption
  if only.t == 'Image' and noted then
    -- The writer would still hide the whole caption, marks and all, where
    -- its text is the alt text's; it compares only a figure that holds its
    -- picture alone (captionIsAlt), so an empty string beside the picture,
    -- which it writes as nothing, leaves the hiding to the spans.
    body[1].content:insert(pandoc.Str(''))
    fig.content = body
  end
  return fig
end

-- A code block on a page and in an EPUB takes keyboard focus, so that one
-- that scrolls, with a line too long for the page or one no space breaks,
-- scrolls by the keys too (WCAG 2.1.1). Pandoc's stylesheets let a code
-- block scroll, and the writer puts the attribute on the element that
-- does: the div around highlighted code, or plain code's pre. Which scroll
-- depends on the window, so every code block takes focus. A presentation's
-- code is given it by oer-reveal.js, only where it scrolls.
local function focusable_code(block)
  if not (FORMAT:match('html') or FORMAT:match('epub')) then return nil end
  if block.attributes.tabindex then return nil end
  block.attributes.tabindex = '0'
  return block
end

-- A source's own colors given what dark mode needs on a page and in an
-- EPUB, whose stylesheets follow the reader's dark mode (own-colors.lua):
-- a text color of its own a partner for it, a background of its own the
-- class page.css keeps the light mode's text on.
local function own_colors(doc)
  if not (FORMAT:match('html') or FORMAT:match('epub')) then return nil end
  return owncolors.dark_partners(doc)
end

-- A div of the source's own whose first block is a heading with
-- attributes of its own (a style, a tabindex) is kept as the div, the
-- heading inside it, on a page and in an EPUB. Pandoc's writers make such
-- a div the heading's section (makeSections, Text/Pandoc/Shared.hs) and
-- merge the two's attributes with the heading's first (combineAttr), so
-- the div's style went where the heading had one: a navy box holding a
-- white heading and white text came out as a section styled as the
-- heading, the text white on the white page, or, without an id, as no
-- section and no div at all. The heading and what follows it go in a div
-- of no attributes, which the writer makes the heading's section and
-- writes as nothing, and the div keeps its own.
local function kept_div(div)
  if not (FORMAT:match('html') or FORMAT:match('epub')) then return nil end
  local first = div.content[1]
  if not (first and first.t == 'Header' and #first.attributes > 0) then
    return nil
  end
  if div.identifier == '' and #div.classes == 0 and #div.attributes == 0 then
    return nil
  end
  div.content = { pandoc.Div(div.content) }
  return div
end

local function hidden_captions(doc)
  if not (FORMAT:match('html') or FORMAT:match('epub') or FORMAT == 'revealjs') then
    return nil
  end
  doc.blocks = doc.blocks:walk({ Figure = hidden_caption })
  return doc
end

-- Each such formula in the body, but in a heading, whose text the writer
-- reads, a raw formula giving it none: an EPUB's contents and its
-- chapter's title. There the formula keeps its TeX, \displaystyle and all,
-- in text style. A picture's description holds none by now, each its text
-- there (formula_alts).
local function display_styles(doc)
  if not (FORMAT:match('html') or FORMAT:match('epub') or FORMAT == 'revealjs') then
    return nil
  end
  doc.blocks = doc.blocks:walk({
    traverse = 'topdown',
    Header = function(h) return h, false end,
    Math = display_style,
  })
  return doc
end

-- Whether the edition keeps a passage for readers (an audience
-- attribute): one with no edition keeps every passage.
local function for_readers(spec)
  if AUDIENCE == nil then return true end
  for word in spec:gmatch('[^%s,]+') do
    if AUDIENCE[word] then return true end
  end
  return false
end

local function resolve(el)
  local spec = el.attributes['targets']
  local readers = el.attributes['audience']
  if spec == nil and readers == nil then
    if el.classes:includes('embed') then
      return embed(el, el.t == 'Div')
    end
    return nil
  end
  if spec ~= nil and not wanted(spec) then return {} end
  if readers ~= nil and not for_readers(readers) then return {} end
  if readers ~= nil and AUDIENCE == nil and SOURCE_WRITERS[FORMAT] then
    -- A source again keeps the passage as the author wrote it, less a
    -- targets attribute this target has answered.
    el.attributes['targets'] = nil
    return el
  end
  return el.content
end

-- Text written twice, once for the eye and once for a screen reader: an
-- element hidden from a screen reader (aria-hidden), beside one hidden
-- from the eye, by a class (sr-only and its kin) or a style that sets it
-- absolutely and clips it, or shrinks it, to nothing: "~4 hrs" beside
-- "About 4 hours", a lesson's number beside "Lesson 1: Introduction".
-- A page and an EPUB hide each as the author meant; a writer with neither
-- styles nor ARIA, Word's, LaTeX's, PowerPoint's, sets both for every
-- reader ("~4 hrsAbout 4 hours"). There the screen reader's words are
-- kept, which say the most, and the other's go, a loss the fidelity
-- report names: where an element hidden from a screen reader has, beside
-- it in the same paragraph or list of blocks, past spaces and line breaks
-- (html-source.lua puts one between two spans each set on a line of its
-- own, a lesson's number over its sr-only "Lesson 1: "), one hidden from
-- the eye, or
-- something that opens with one (after it) or ends with one (before it),
-- through a link, a span, emphasis, a heading, or a div. Not for Pandoc's
-- Markdown, a source again, whose file keeps both, as the author wrote
-- them, with their attributes; AsciiDoc's keeps a class and not
-- aria-hidden, so the pair is shown there too. An element hidden from one
-- reader alone, with no partner, is kept.
local EYE_HIDDEN_CLASSES = { ['sr-only'] = true, ['visually-hidden'] = true,
                             visuallyhidden = true, ['screen-reader-text'] = true,
                             ['screen-reader-only'] = true, ['element-invisible'] = true }
local EDGE_HOLDERS = { Span = true, Strong = true, Emph = true, Link = true, Underline = true,
                       SmallCaps = true, Strikeout = true, Div = true, Para = true,
                       Plain = true, Header = true }
local MAX_EDGE_DEPTH = 32

-- A style's declarations, {property = value}, in small letters, each
-- found once, at its semicolon.
local function declarations(style)
  local found = {}
  for declaration in ((style or '') .. ';'):gmatch('([^;]*);') do
    local property, value = declaration:match('^%s*([%w-]+)%s*:(.*)$')
    if property then found[property:lower()] = value:lower() end
  end
  return found
end

local function hidden_from_eye(el)
  if not el or (el.t ~= 'Span' and el.t ~= 'Div') then return false end
  for _, class in ipairs(el.classes) do
    if EYE_HIDDEN_CLASSES[class:lower()] then return true end
  end
  local style = el.attributes.style
  if not style then return false end
  local found = declarations(style)
  local position = (found.position or ''):match('^%s*(%a+)')
  if position ~= 'absolute' and position ~= 'fixed' then return false end
  if found.clip or found['clip-path'] then return true end
  local function tiny(value)
    return value and (value:match('^%s*0') or value:match('^%s*1px')) ~= nil
  end
  return tiny(found.width) and tiny(found.height)
end

local function hidden_from_reader(el)
  return (el.t == 'Span' or el.t == 'Div')
    and (el.attributes['aria-hidden'] or ''):lower():match('^%s*true%s*$') ~= nil
end

local function is_blank(el)
  return el and (el.t == 'Space' or el.t == 'SoftBreak' or el.t == 'LineBreak')
end

-- The element of list beside index i, step 1 after it or -1 before, past
-- spaces and line breaks.
local function beside(list, i, step)
  local j = i + step
  while is_blank(list[j]) do j = j + step end
  return list[j]
end

-- Whether el is hidden from the eye, or opens with (first) or ends with
-- such an element, through what holds it.
local function edge_hidden(el, first, depth)
  if el == nil or depth > MAX_EDGE_DEPTH then return false end
  if hidden_from_eye(el) then return true end
  if not EDGE_HOLDERS[el.t] then return false end
  local content = el.content
  return edge_hidden(beside(content, first and 0 or #content + 1, first and 1 or -1),
                     first, depth + 1)
end

-- A block hidden from a screen reader: a div so, or a paragraph that
-- holds nothing but a span so.
local function block_hidden_from_reader(block)
  if block.t == 'Div' then return hidden_from_reader(block) end
  if block.t ~= 'Para' and block.t ~= 'Plain' then return false end
  local only = nil
  for _, inline in ipairs(block.content) do
    if not is_blank(inline) then
      if only then return false end
      only = inline
    end
  end
  return only ~= nil and hidden_from_reader(only)
end

-- list without each element hidden_here says is hidden from a screen
-- reader that has a partner hidden from the eye beside it, and a space
-- the element leaves at an edge or doubled, of the two it stood between a
-- line break kept; nil where none goes.
local function partners_dropped(list, hidden_here)
  local out, changed, skip_space, dropped = pandoc.List(), false, false, false
  for i, el in ipairs(list) do
    dropped = false
    if skip_space and is_blank(el) then
      skip_space = false
      if el.t == 'LineBreak' and #out > 0 then out[#out] = el end
    elseif hidden_here(el) and (edge_hidden(beside(list, i, 1), true, 0)
                                or edge_hidden(beside(list, i, -1), false, 0)) then
      lost('screen-reader-pair', pandoc.utils.stringify(el))
      changed, dropped = true, true
      skip_space = #out == 0 or is_blank(out[#out])
    else
      skip_space = false
      out:insert(el)
    end
  end
  if not changed then return nil end
  if dropped and is_blank(out[#out]) then out:remove(#out) end
  return out
end

local function screen_reader_pairs(doc)
  if FORMAT == 'markdown' or FORMAT:match('html') or FORMAT:match('epub')
      or FORMAT == 'revealjs' then
    return nil
  end
  return doc:walk({
    Inlines = function(inlines) return partners_dropped(inlines, hidden_from_reader) end,
    Blocks = function(blocks) return partners_dropped(blocks, block_hidden_from_reader) end,
  })
end

-- A page with no title is named by its own name in <title>, not by
-- the intermediate's file name, which is what Pandoc falls back to
-- ("costs.filtered").
local function own_name()
  local name = (PANDOC_STATE.input_files[1] or ''):match('([^/\\]+)$') or ''
  return (name:gsub('%.json$', ''):gsub('%.filtered$', ''))
end

-- A title's words with each formula as its text, as title-formulas.lua
-- noted it (texts, from formula-texts), for a page's <title>, where
-- Pandoc's writer gives a formula's TeX ("The x^2 law"); a formula it
-- didn't note is its TeX still.
local function title_text(title, texts)
  if pandoc.utils.type(title) ~= 'Inlines' then return pandoc.utils.stringify(title) end
  return pandoc.utils.stringify(title:walk({
    Math = function(math_)
      local text = texts and texts[math_.text]
      if text ~= nil then return pandoc.Str(pandoc.utils.stringify(text)) end
    end,
  }))
end

-- Whether a title holds a formula.
local function holds_formula(title)
  local found = false
  if pandoc.utils.type(title) == 'Inlines' then
    title:walk({ Math = function() found = true end })
  end
  return found
end

-- The mark a page's only H1 left in the box with a background it was
-- lifted out of (html-source.lua's take_h1), so that the title could be
-- taken from it: a navy banner holding a label over the H1 held the label
-- alone, under the page's title. Found through divs from the page's top,
-- as the lift went, where the page puts the heading back in a div of no
-- attributes, which the writer makes the heading's section and writes as
-- nothing, so that a box the heading opens keeps its own (kept_div). A
-- book (EPUB, PDF) starts a chapter at a heading at the top, and Word,
-- Markdown, and AsciiDoc write the title's heading first: the mark is
-- dropped there, as it is wherever it's left, and a box that held the
-- heading alone with it, which drew an empty band under the title.
local TITLE_PLACE = 'own-title-place'

local function title_place(blocks)
  for _, block in ipairs(blocks) do
    if block.t == 'Div' then
      if block.classes:includes(TITLE_PLACE) and #block.content == 0 then
        return block
      end
      local found = title_place(block.content)
      if found then return found end
    end
  end
  return nil
end

local function empty_place(block)
  return block.t == 'Div' and block.classes:includes(TITLE_PLACE) and #block.content == 0
end

-- A div that holds nothing but marks left empty, and no id a link may
-- lead to, is one itself, from the inside out: each div is read once,
-- however deep a stranger's page nests them.
local function emptied(div)
  if div.identifier ~= '' or #div.content == 0 or div.classes:includes(TITLE_PLACE) then
    return nil
  end
  for _, block in ipairs(div.content) do
    if not empty_place(block) then return nil end
  end
  return pandoc.Div({}, pandoc.Attr('', { TITLE_PLACE }))
end

local function put_back(place, heading)
  place.content = { heading }
  place.attr = pandoc.Attr()
end

-- A page's H1 that stayed a heading of its own (promote_h1_to_title left
-- the page its declared title) stands before the box it was lifted out
-- of, which holds the mark, and goes back there on the page.
local function title_places(doc)
  if TITLE_WRITER == 'html' then
    for i = 2, #doc.blocks do
      local place = doc.blocks[i].t == 'Div' and title_place({ doc.blocks[i] })
      if place then
        local heading = doc.blocks[i - 1]
        if heading.t == 'Header' and heading.level == 1 then
          doc.blocks:remove(i - 1)
          put_back(place, heading)
        end
        break
      end
    end
  end
  return doc:walk({ Div = emptied }):walk({ Div = function(div)
    if empty_place(div) then return {} end
    if div.classes:includes(TITLE_PLACE) then
      div.classes = div.classes:filter(function(class) return class ~= TITLE_PLACE end)
      return div
    end
  end })
end

-- A page whose title is its own H1 (the filter marked it title-heading,
-- having taken the heading out of the body so the split, the contents,
-- and the numbering find the title in one place) gets the heading back as
-- its first block, its id with it, or on the page in the box it was
-- lifted out of (title_place). HTML then names the page with
-- pagetitle, for <title>, and has no title block to say it twice; Word
-- gets a Heading 1 rather than a Title paragraph (docxtarget.py puts the
-- title in the file's properties); Markdown and AsciiDoc keep the title in
-- their metadata as well. A page with a subtitle, date, or abstract keeps
-- the HTML title block, which shows them under the title.
local function title_heading(doc)
  local meta = doc.meta
  local marked = meta['title-heading']
  meta['title-heading'] = nil
  local id = meta['title-id'] and pandoc.utils.stringify(meta['title-id']) or ''
  meta['title-id'] = nil
  meta['title-index'] = nil
  -- What the page is (page-type, from the heading's epub:type or class)
  -- goes back on the heading in Markdown, as Pandoc's own syntax for it;
  -- an HTML page, which isn't XHTML, can't carry epub:type.
  local page_type = meta['page-type'] and pandoc.utils.stringify(meta['page-type']) or ''
  meta['page-type'] = nil
  -- A deck's slide level, which decks.py recorded when the deck was read,
  -- and the PDF's writer is given as an option.
  meta['deck-slide-level'] = nil
  -- The formulas of the headings and the title as text, which the split
  -- and the EPUB's titles read (title-formulas.lua), and <title> below.
  local texts = meta['formula-texts']
  meta['formula-texts'] = nil
  -- The page's language, which convert.py decided once for every target
  -- (lib/languages.py): the page's lang, in place of the book's that -M
  -- gave, for every writer but Markdown's and AsciiDoc's, whose lang is
  -- what the author decided, set in the intermediate already.
  local language = meta[LANGUAGE_KEY] and pandoc.utils.stringify(meta[LANGUAGE_KEY]) or ''
  meta[LANGUAGE_KEY] = nil
  if language ~= '' and not SOURCE_WRITERS[FORMAT] then
    meta.lang = pandoc.MetaString(language)
  end
  -- The page's author, which the filter keeps apart where only its byline
  -- is hidden (author_byline: meta, figures-and-tables.lua): a Markdown
  -- or an AsciiDoc file's own metadata, which a run reading the file back
  -- takes for the page's author; a Word file's properties have it from
  -- docxtarget.py; and an HTML page has it in its head already.
  local author = meta['byline-author']
  meta['byline-author'] = nil
  if author ~= nil and SOURCE_WRITERS[FORMAT] and meta.author == nil then
    meta.author = author
  end
  -- A declared title with a formula, which Pandoc's writers give the
  -- formula's TeX where they make the title text ("The x^2 law"): its
  -- formulas as text in <title>, where the HTML writer shows the title in
  -- the title block, and a deck's reveal.js presentation's; and in a
  -- deck's PDF's properties and its PowerPoint file's, title-meta, which
  -- the PDF's template gives hyperref and deck-pptx.lua takes for the
  -- file's title.
  if holds_formula(meta.title) then
    local text = pandoc.MetaString(title_text(meta.title, texts))
    if (TITLE_WRITER == 'html' or FORMAT == 'revealjs') and meta.pagetitle == nil then
      meta.pagetitle = text
    elseif (FORMAT == 'beamer' or FORMAT == 'pptx') and meta['title-meta'] == nil then
      meta['title-meta'] = text
    end
  end
  if not marked or meta.title == nil or TITLE_WRITER == '' then return doc end
  if TITLE_WRITER == 'html' and TITLE_BLOCK
      and (meta.subtitle or meta.date or meta.abstract) then
    -- The title block shows the title, the subtitle, date, and abstract
    -- under it, and the heading isn't written; where the title is the
    -- heading's words, with a formula among them, it shows the heading,
    -- the formula as a formula, where it had shown the title's text
    -- ("Limits a/b"), and <title> has the text.
    if holds_formula(marked) and title_text(marked, texts) == title_text(meta.title, texts) then
      meta.pagetitle = pandoc.MetaString(title_text(meta.title, texts))
      meta.title = pandoc.MetaInlines(marked)
    end
    return doc
  end
  local content = marked
  if pandoc.utils.type(content) ~= 'Inlines' then
    content = pandoc.Inlines(pandoc.utils.stringify(content))
  end
  -- The heading's two notes in a row a comma's mark apart, as any
  -- heading's are (separate_notes, which ran before it was back).
  if not SOURCE_WRITERS[FORMAT] then
    content = comma_notes(content, function() return note_comma(true) end) or content
  end
  local attributes = {}
  if TITLE_WRITER == 'markdown' and page_type ~= '' then
    attributes = { ['epub:type'] = page_type }
  end
  local heading = pandoc.Header(1, content, pandoc.Attr(id, {}, attributes))
  local place = TITLE_WRITER == 'html' and title_place(doc.blocks)
  if place then
    put_back(place, heading)
  else
    doc.blocks:insert(1, heading)
  end
  if TITLE_WRITER == 'html' then
    meta.pagetitle = pandoc.MetaString(title_text(meta.title, texts))
    meta.title = nil
  elseif TITLE_WRITER == 'docx' then
    meta.title = nil
  end
  return doc
end

-- A link color a source gives for its PDF (a beamer deck's linkcolor:
-- blue) reaches the HTML page too, where Pandoc's stylesheet (3.12) writes
-- light-dark(blue, inherit) for it, which isn't CSS, inherit being no
-- color: the Nu checker's CSS checker stopped on it. currentcolor is one,
-- and does in dark mode what inherit would have, so a link takes the text's
-- own color there, underlined, as with no link color at all.
local function link_color(meta)
  if FORMAT:match('html') and not FORMAT:match('epub')
      and meta.linkcolor ~= nil and meta.linkcolordark == nil then
    meta.linkcolordark = pandoc.MetaString('currentcolor')
  end
end

local function drop_title_block(meta)
  link_color(meta)
  -- A page with no title is named in <title> by title-meta, the title for
  -- its metadata, where it has one (a deck with no title slide, from its
  -- properties or its first slide's title: pptxsource.py), else by its
  -- file's name, which Pandoc would give it anyway, saying so.
  -- Pandoc also names a page after the intermediate file if the page has a
  -- title that Pandoc can't make a <title> from: a title with no text (a
  -- picture or a note alone), a list, true, or several paragraphs. For
  -- several paragraphs, use their words as the <title>. For the others, use
  -- the page's own file name.
  local named = meta['title-meta'] and pandoc.utils.stringify(meta['title-meta']) or ''
  local untitled = true
  for _, title in ipairs({ meta.pagetitle or '', meta.title or '' }) do
    local kind = pandoc.utils.type(title)
    local several = kind == 'Blocks'
      and not (#title == 1 and (title[1].t == 'Para' or title[1].t == 'Plain'))
    if several then title = pandoc.utils.blocks_to_inlines(title, { pandoc.Space() }) end
    local words = (kind == 'Inlines' or kind == 'Blocks' or kind == 'string')
      and pandoc.utils.stringify(title) or ''
    if several and not named:match('%S') then
      named = words
    elseif not several and words:match('%S') then
      untitled = false
    end
  end
  if untitled and named:match('%S') then
    meta.pagetitle = pandoc.MetaString(named)
  elseif untitled and own_name() ~= '' then
    meta.pagetitle = pandoc.MetaString(own_name())
    if TITLE_BLOCK then return meta end
  end
  if TITLE_BLOCK then return meta end
  for _, key in ipairs({ 'subtitle', 'date', 'abstract', 'include-before',
                         'include-after' }) do
    meta[key] = nil
  end
  return meta
end

-- An HTML page has no namespaces, so an attribute in one, a word's sounds
-- (ssml:ph) or a section's part in the book (epub:type), says nothing
-- there and isn't valid (the Nu checker's "Attribute ssml:ph not allowed
-- on element span"). An EPUB's pages are XHTML and keep both, declared
-- (build-epub.py's with_prefixes); a Markdown or AsciiDoc file keeps them
-- to be read back.
local function without_namespaces(doc)
  if FORMAT:match('epub') or not (FORMAT:match('html') or FORMAT == 'revealjs') then
    return nil
  end
  local function clear(attributes)
    local gone = {}
    for name in pairs(attributes) do
      if name:match('^[%w_.-]+:') and not name:match('^xml:') then gone[#gone + 1] = name end
    end
    for _, name in ipairs(gone) do attributes[name] = nil end
    return #gone > 0
  end
  local function one(el) if clear(el.attributes) then return el end end
  local function rows(list)
    local changed = false
    for _, row in ipairs(list) do
      changed = clear(row.attr.attributes) or changed
      for _, cell in ipairs(row.cells) do
        changed = clear(cell.attr.attributes) or changed
      end
    end
    return changed
  end
  return doc:walk({
    Span = one, Div = one, Header = one, Link = one, Image = one, Code = one,
    CodeBlock = one, Figure = one,
    Table = function(tbl)
      local changed = clear(tbl.attributes)
      changed = rows(tbl.head.rows) or changed
      for _, body in ipairs(tbl.bodies) do
        changed = rows(body.head) or changed
        changed = rows(body.body) or changed
      end
      changed = rows(tbl.foot.rows) or changed
      if changed then return tbl end
    end,
  })
end

-- The footer setting at the end of a Markdown or AsciiDoc target's file,
-- from the document pagefooter.py writes: added before any other filter
-- runs, so the file's own filters write it as they write the page
-- (markdown-source.lua makes it an open block in AsciiDoc), and reading
-- the file back takes it out again (figures-and-tables.lua).
local FOOTER_JSON = os.getenv('FOOTER_JSON') or ''
local function add_footer(doc)
  if FOOTER_JSON == '' then return nil end
  local fh = io.open(FOOTER_JSON, 'r')
  if not fh then return nil end
  local blocks = pandoc.read(fh:read('a'), 'json').blocks
  fh:close()
  if #blocks == 0 then return nil end
  doc.blocks:insert(pandoc.Div(blocks, pandoc.Attr('', { 'oer-footer' })))
  return doc
end

return {
  { Pandoc = add_footer },
  -- A passage for other targets is gone before anything is made of what
  -- it holds: in one pass, Pandoc gives each image and link to its
  -- function before the div or span around it, and an EPUB reported a
  -- picture on another server and a link to a file it left out.
  { Div = resolve, Span = resolve },
  { Math = empty_last_row },
  { Pandoc = screen_reader_pairs },
  -- A formula in a picture's description is its text before an EPUB names
  -- a link by the description, and a caption is compared with the alt
  -- text, or with that link's text, once the link is made, and before a
  -- formula in display style is raw HTML.
  { Pandoc = formula_alts },
  with_players,
  { Image = remote_image, Link = local_file_link },
  { Pandoc = hidden_captions },
  { Link = notes_after },
  separate_notes,
  { Pandoc = display_styles },
  { Pandoc = own_colors },
  { Pandoc = without_namespaces },
  { Div = kept_div },
  { CodeBlock = focusable_code },
  { Pandoc = title_heading },
  { Pandoc = title_places },
  { Meta = drop_title_block },
}
