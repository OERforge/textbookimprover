--[[
html-source.lua

Runs when an HTML source is read, before anything else sees it, and
does for HTML what markdown-source.lua's reading half does for
Markdown: what the page says about itself becomes a declaration, and
what an earlier run of this pipeline derived is taken out so it can be
derived again. With it, converting a page this pipeline wrote changes
nothing, which is the test.

  - Pandoc's own title block (<header id="title-block-header">) is
    dropped, and the writer will write it again. The title is in
    <title>, which the reader puts in the metadata. The subtitle and
    the date are only in the block, as <p class="subtitle"> and
    <p class="date">, and the reader keeps no attribute of a paragraph
    (Readers/HTML.hs, pPara), so they are read out of the file itself:
    the block is Pandoc's template's and has one form.
  - A table's scroll wrapper (<div class="table-wrapper">) is unwrapped;
    the filter wraps every data table itself.
  - A layout table, role="presentation" or role="none" (ARIA's other
    name for the same thing), is declared as one: role="presentation"
    and data-th-marker="layout", which the header pre-pass and the
    filter read as they read a header declaration, so every step after
    this one sees one mark. Its <th> cells declare nothing, and it isn't
    split at header rows: the role says it has none.
  - A table that has a header row, or whose body rows each open with a
    <th>, is declared: data-th-marker says first-row, first-column, or
    both, exactly as a ::: matrix div does for a Markdown table. The
    HTML reader works out the header column from the <th> cells when
    every row agrees (Readers/HTML/Table.hs); without a declaration the
    filter would set it back to none, because a Word table never has
    one to keep. A table with no <th> anywhere is left undeclared, and
    the run reports it like any other. A head row that is one cell
    across the table is its title or a band, not a header row.
  - A header row written inside <tbody>, which is where Pressbooks and
    most editors put one, is read as that body's own head rows
    (pTableBody's bodyheads) and would be written back inside the
    body. When the table has no head and its first body opens with
    such rows, they are the table's head and are moved there.

  - A <section> or <header> is opened up and its contents stand where
    it stood. Every generator wraps a heading and what follows it in a
    <section> (Asciidoctor, Scribble, Pandoc's own --section-divs), and
    the split cuts only at headings that are not inside something, so
    a chapter-per-section book arrived as one page however it was
    declared. The reader moves a heading's id onto the section when the
    two agree (pDiv), so the id goes back on the heading; any other id
    a section had is kept as an empty anchor.
  - So is a page's main element when the reader keeps it whole: a
    <main> with an id or a class (WordPress's <main id="main"
    class="site-main">) or any element with role="main" (Sphinx's
    <div class="body" role="main">). The reader takes out the contents
    of a lone <main> with neither, and keeps the element otherwise
    (extractMain, Readers/HTML.hs). Every page convert.py writes has a
    <main> of its own, so one kept inside it was a second main landmark,
    which a page may not have, and read back, the page twice over: with
    two, the reader keeps both.
  - An empty span holding an id inside a heading (an anchor, like the
    <a name> Scribble puts in every heading) moves out of it: the id
    becomes the heading's when it has none, and an empty anchor before
    the heading otherwise. Pandoc's EPUB writer builds the navigation
    from a heading's inlines, and an empty span in a nav entry is an
    epubcheck error (11 of them in one book).
  - A page's only h1, when it sits inside wrappers (Pressbooks puts it
    in section > div.chapter > div.chapter-title-wrap), is lifted out to
    stand before them, where promote_h1_to_title can see it. Left where
    it was, the page's <title> became the title ("1.3. Information
    Systems Components -- Information Systems for Business and Beyond")
    and the chapter's own h1 a second one, on 166 of 168 pages. Lifted
    out of a box with a background of its own, it leaves behind the
    colors its style gave it for that background, which on the page
    left it white on white where it stayed a heading of its own; and it
    leaves a mark where it was, where the page's writer puts it back
    (target-blocks.lua): a navy banner holding a label over the h1 held
    the label alone, under the page's title.
  - HTML's obsolete presentational attributes (align, valign, bgcolor,
    cellpadding, hspace, and their kind) are dropped from what keeps its
    attributes: a div, a span, an image, a link, a heading, a table.
    XHTML allows them nowhere, and a stylesheet is where their work
    goes; a table cell's align the reader has already made alignment.
  - A page's title that ends with the book's own title after a separator
    ("Copyright -- Information Systems for Business and Beyond") loses the
    suffix: a site or an exporter adds the book's name to every page's
    <title>, and the book's name is the book's, not the page's. The book's
    title comes from project.yaml, which convert.py passes in BOOK_TITLE.
    A title that is only the book's name, which many EPUBs give every
    page, is none where the page has one h1 and the book more pages than
    this (BOOK_PAGES), so the h1 is the title (figures-and-tables.lua).
    A page with no h1, or several, keeps it.
  - Bold and italic written as a style (<span style="font-weight:
    bold">, as Scribble and many editors' exports write them) are Strong
    and Emph, which is what the reader makes of <b> and <i>: a header
    row bold that way is a header row the census can see. The rest of
    the span's style stays on it, a label's own color and size, which
    had gone with the weight.
  - A span whose style sets it on a line of its own (display: block,
    flex, grid, table, list-item, or flow-root) keeps the line: the
    reader drops the display with the rest of the style, and a label
    so set ("<span style="display:block">Part I</span>Lesson Overview",
    "Key Idea" over its paragraph's first words) ran into the text
    beside it, in every target. A line break stands on each side of it
    in its paragraph, where something on that side is there to be
    separated, any space beside it taken into the break. In a heading,
    whose words a table of contents and an EPUB's navigation read, a
    label so set ("Part I" over "Lesson Overview") is set apart by a
    colon and a space ("Part I: Lesson Overview"), or a space alone
    where it already ends in punctuation. The display goes from what's
    left of its style, the break doing its work. lib/pagestyles.py
    gives the same display to what a page's own <style> sets so, as an
    unpacked page arrives.
  - A formula in a span of class displaystyle is set in display style:
    \displaystyle opens its TeX, and the span goes, where it had nothing
    else of its own. MathML says so with an <mstyle
    displaystyle="true">, which the reader drops, texmath reading
    MathML's display style nowhere; the CNX unpacker marks so a worked
    example's step OpenStax set in display style. A page this pipeline
    wrote has the formula's TeX as its MathML's annotation, which the
    reader reads in the MathML's place, \displaystyle and all
    (target-blocks.lua writes its mstyle).
  - A table column with nothing in any of its cells (Scribble puts one
    between every pair of real columns, to space them) is dropped; a
    cell spanning it narrows by one. A screen reader announces every
    empty cell, and the column carried nothing.
  - A table with nothing in it at all is dropped.
  - Raw HTML is html-raw.lua's, which runs before this filter on a
    source and alone on a finished page.
  - An aria-describedby or aria-labelledby that names an id the page no
    longer has is dropped, the rest of its list kept. WordPress points
    every <figure> at its own <figcaption> that way, the reader keeps
    no id of a figcaption, and an ARIA reference to nothing is an error
    in every checker (118 of them in one Pressbooks book's EPUB).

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

local MARKER_ATTR = 'data-th-marker'

local OBSOLETE = { align = true, valign = true, bgcolor = true,
                   background = true, cellpadding = true, cellspacing = true,
                   hspace = true, vspace = true, frame = true, rules = true,
                   clear = true, nowrap = true, char = true, charoff = true,
                   axis = true }

local function drop_obsolete(el)
  local changed = false
  local kept = {}
  for _, pair in ipairs(el.attr.attributes) do
    if OBSOLETE[pair[1]:lower()] then changed = true
    else kept[#kept + 1] = pair end
  end
  if changed then el.attr.attributes = kept end
  return changed
end


local function header_columns(tbl)
  local found = nil
  for _, body in ipairs(tbl.bodies) do
    if #body.body > 0 then
      local n = body.row_head_columns or 0
      if found == nil then found = n elseif found ~= n then return 0 end
    end
  end
  return found or 0
end

local function lift_body_head(tbl)
  -- One body only: with several, each body's head is its group's (a
  -- row-group header), not the table's column headers.
  if #tbl.head.rows > 0 or #tbl.bodies ~= 1 then return false end
  local body = tbl.bodies[1]
  if body == nil or #body.head == 0 then return false end
  tbl.head = pandoc.TableHead(body.head, tbl.head.attr)
  body.head = {}
  return true
end

-- A style without its declarations of the properties drop names (in
-- small letters), the rest as written; nil where nothing is left. Each
-- declaration is found once, at its semicolon.
local function without_properties(style, drop)
  local kept = {}
  for declaration in (style .. ';'):gmatch('([^;]*);') do
    local property = declaration:match('^%s*([%w-]+)%s*:')
    if declaration:match('%S') and not (property and drop[property:lower()]) then
      kept[#kept + 1] = declaration
    end
  end
  if #kept == 0 then return nil end
  return table.concat(kept, ';')
end

-- A span whose style makes it bold or italic is Strong or Emph, and keeps
-- the rest of its style: a label's own color and size, which went with
-- the weight (a course's blue "Part I" over its lesson's heading).
local FONT_FACE = { ['font-weight'] = true, ['font-style'] = true }
local function styled(span)
  local style = (span.attributes.style or ''):lower()
  local bold = style:match('font%-weight%s*:%s*bold') or
    style:match('font%-weight%s*:%s*bolder') or
    style:match('font%-weight%s*:%s*[6-9]00')
  local italic = style:match('font%-style%s*:%s*italic') or
    style:match('font%-style%s*:%s*oblique')
  if not bold and not italic then return nil end
  local content = span.content
  if italic then content = { pandoc.Emph(content) } end
  if bold then content = { pandoc.Strong(content) } end
  span.attributes.style = without_properties(span.attributes.style, FONT_FACE)
  local others = false
  for _ in pairs(span.attributes) do others = true; break end
  if span.identifier == '' and #span.classes == 0 and not others then
    return content
  end
  span.content = content
  return span
end

local function blank_cell(cell)
  if pandoc.utils.stringify(cell.contents):gsub('[%s\u{00A0}]', '') ~= ''
  then
    return false
  end
  local holds = false
  pandoc.Blocks(cell.contents):walk({
    Image = function() holds = true end, Math = function() holds = true end,
    RawInline = function() holds = true end, Table = function() holds = true end,
    -- stringify gives a code block nothing, so a column of listings was
    -- dropped as empty.
    CodeBlock = function() holds = true end, Code = function() holds = true end,
    RawBlock = function() holds = true end,
  })
  return not holds
end

local function table_rows(tbl)
  local rows = {}
  for _, row in ipairs(tbl.head.rows) do rows[#rows + 1] = row end
  for _, body in ipairs(tbl.bodies) do
    for _, row in ipairs(body.head) do rows[#rows + 1] = row end
    for _, row in ipairs(body.body) do rows[#rows + 1] = row end
  end
  for _, row in ipairs(tbl.foot.rows) do rows[#rows + 1] = row end
  return rows
end

-- Drop every column whose cells are all empty, or span it along with a
-- column that stays. Returns true when the table changed.
local function drop_empty_columns(tbl)
  local rows = table_rows(tbl)
  local ncols = #tbl.colspecs
  if ncols < 2 then return false end
  local at = {}                              -- at[r][c] = { cell, row, first }
  for r = 1, #rows do at[r] = at[r] or {} end
  for r, row in ipairs(rows) do
    local c = 1
    for index, cell in ipairs(row.cells) do
      while at[r][c] do c = c + 1 end
      for dr = 0, cell.row_span - 1 do
        for dc = 0, cell.col_span - 1 do
          at[r + dr] = at[r + dr] or {}
          at[r + dr][c + dc] = { cell = cell, row = r, index = index,
                                 first = (dr == 0 and dc == 0) }
        end
      end
      c = c + cell.col_span
    end
  end
  local empty = {}
  for c = 1, ncols do
    local lone, ok = 0, true
    for r = 1, #rows do
      local slot = at[r][c]
      if slot then
        if slot.cell.col_span == 1 then
          if blank_cell(slot.cell) then lone = lone + 1 else ok = false end
        end
      end
    end
    empty[c] = ok and lone > 0
  end
  local kept = 0
  for c = 1, ncols do if not empty[c] then kept = kept + 1 end end
  if kept == ncols or kept == 0 then return false end
  local drop, narrow = {}, {}
  for c = 1, ncols do
    if empty[c] then
      for r = 1, #rows do
        local slot = at[r][c]
        if slot and slot.first and slot.cell.col_span == 1 then
          drop[slot.cell] = true
        elseif slot and slot.cell.col_span > 1 and r == slot.row then
          narrow[slot.cell] = (narrow[slot.cell] or 0) + 1
        end
      end
    end
  end
  for _, row in ipairs(rows) do
    local cells = pandoc.List({})
    for _, cell in ipairs(row.cells) do
      if not drop[cell] then
        if narrow[cell] then cell.col_span = math.max(1, cell.col_span - narrow[cell]) end
        cells:insert(cell)
      end
    end
    row.cells = cells
  end
  local specs = {}
  for c = 1, ncols do if not empty[c] then specs[#specs + 1] = tbl.colspecs[c] end end
  tbl.colspecs = specs
  return true
end

local function empty_table(tbl)
  for _, row in ipairs(table_rows(tbl)) do
    for _, cell in ipairs(row.cells) do
      if not blank_cell(cell) then return false end
    end
  end
  return pandoc.utils.stringify(tbl.caption.long) == ''
end

-- A row of <th scope="col"> partway down a table's body is a second
-- header row: the source is two tables, one under the other, each with its
-- own column headers. Pandoc has no header cells in a body, so the row
-- would be read as data, and only the scope it carried would be left, on a
-- <td>. The table is split there instead, the row heading the part below.
local function header_row(row)
  if #row.cells < 2 then return false end
  for _, cell in ipairs(row.cells) do
    if cell.attr.attributes.scope ~= 'col' then return false end
  end
  return true
end

local function split_at_header_rows(tbl)
  if #tbl.bodies ~= 1 then return nil end
  local rows, cuts = tbl.bodies[1].body, {}
  for i, row in ipairs(rows) do
    if i > 1 and header_row(row) then cuts[#cuts + 1] = i end
  end
  if #cuts == 0 then return nil end
  local parts, start = {}, 1
  cuts[#cuts + 1] = #rows + 1
  for n, cut in ipairs(cuts) do
    local part = tbl:clone()
    local body = part.bodies[1]
    local slice = pandoc.List({})
    for i = start, cut - 1 do slice:insert(rows[i]:clone()) end
    if n > 1 then
      -- The part's own header row heads it; the caption and the ids stay
      -- with the first part. (A table's head and bodies are copies when
      -- read: each is changed, then assigned back.)
      local head = part.head
      head.rows = pandoc.List({ slice:remove(1) })
      part.head = head
      part.caption = pandoc.Caption()
      part.attr.identifier = ''
      body.attr.identifier = ''
      body.head = pandoc.List({})   -- the first part's header, as the reader left it
    end
    body.body = slice
    part.bodies = pandoc.List({ body })
    parts[#parts + 1] = part
    start = cut
  end
  return parts
end

-- A head row that is one cell across a table of several columns is the
-- table's title or its first band, which the pre-pass makes a caption row
-- or splits at: it heads no column. Counted as a header row, it declared
-- one, and the first row of data was made the header row once the title
-- or the band had gone to the caption.
local function spans_table(row, width)
  return width > 1 and #row.cells == 1 and (row.cells[1].col_span or 1) >= width
end

local function drop_scopes(tbl)
  -- scope="col" on a cell below the header rows: Pandoc can't place it,
  -- and the writer would put it on a <td>. Other scopes stay: the filter
  -- sets or clears "row" itself, and a band written as a row-group header
  -- (scope="rowgroup") is how that HTML reads back with its bands.
  local function rows(list)
    for _, row in ipairs(list) do
      for _, cell in ipairs(row.cells) do
        if cell.attr.attributes.scope == 'col' then cell.attr.attributes.scope = nil end
      end
    end
  end
  for _, body in ipairs(tbl.bodies) do rows(body.body) end
  rows(tbl.foot.rows)
end

local LAYOUT_ROLES = { presentation = true, none = true }

function Table(tbl)
  local layout = LAYOUT_ROLES[tbl.attr.attributes.role] ~= nil
  local parts = not layout and split_at_header_rows(tbl)
  if parts then
    local out = pandoc.Blocks({})
    for _, part in ipairs(parts) do
      local done = Table(part)
      if done then out:extend(done.t == 'Table' and { done } or done) end
    end
    return out
  end
  if empty_table(tbl) then return {} end
  drop_scopes(tbl)
  drop_obsolete(tbl)
  drop_empty_columns(tbl)
  if layout then
    tbl.attr.attributes.role = 'presentation'
    tbl.attr.attributes[MARKER_ATTR] = 'layout'
    return tbl
  end
  if tbl.attr.attributes[MARKER_ATTR] then return tbl end
  lift_body_head(tbl)
  local row = false
  for _, head_row in ipairs(tbl.head.rows) do
    if not spans_table(head_row, #tbl.colspecs) then row = true end
  end
  local column = header_columns(tbl) > 0
  local value = (row and column and 'both') or (row and 'first-row')
    or (column and 'first-column') or nil
  -- Returned even with nothing to declare: a handler that returns nil
  -- keeps the table as it was read, discarding the columns dropped and
  -- the attributes removed above.
  if value ~= nil then tbl.attr.attributes[MARKER_ATTR] = value end
  return tbl
end

-- What stands between the first open and the first close after it, as
-- text:match(open .. '(.-)' .. close) gives with each escaped, found with
-- two plain searches: that pattern scans to the end of a stranger's page
-- from every open it meets, the square of the page's length where no close
-- follows.
local function between(text, open, close)
  local _, stop = text:find(open, 1, true)
  if not stop then return nil end
  local finish = text:find(close, stop + 1, true)
  if not finish then return nil end
  return text:sub(stop + 1, finish - 1)
end

local function title_block_fields()
  local name = PANDOC_STATE.input_files[1]
  local handle = name and io.open(name, 'r')
  if handle == nil then return {} end
  local markup = handle:read('a')
  handle:close()
  local block = between(markup, '<header id="title-block-header">', '</header>')
  if block == nil then return {} end
  local fields = {}
  for _, class in ipairs({ 'subtitle', 'date' }) do
    local inner = between(block, '<p class="' .. class .. '">', '</p>')
    if inner then
      local blocks = pandoc.read(inner, 'html').blocks
      if blocks[1] and blocks[1].content then
        fields[class] = pandoc.MetaInlines(blocks[1].content)
      end
    end
  end
  return fields
end

local SEPARATORS = { ' -- ', ' | ', ' \u{2013} ', ' \u{2014} ', ' - ',
                     ' \u{00B7} ' }

local function spaced_once(text)
  return (text:gsub('%s+', ' '):gsub('^ ', ''):gsub(' $', ''))
end

-- Whether a page's title says only what book it's in. Every page of a
-- website made from such a book was called by the book's name, with that as
-- a first H1 over the page's own.
local function only_the_books(title)
  local book = spaced_once(os.getenv('BOOK_TITLE') or '')
  return book ~= '' and (tonumber(os.getenv('BOOK_PAGES') or '') or 0) > 1
    and pandoc.text.lower(spaced_once(title)) == pandoc.text.lower(book)
end

local function without_book_title(title)
  local book = spaced_once(os.getenv('BOOK_TITLE') or '')
  if book == '' then return nil end
  title = spaced_once(title)
  for _, sep in ipairs(SEPARATORS) do
    local suffix = sep .. book
    if #title > #suffix
        and title:sub(-#suffix):lower() == suffix:lower() then
      local rest = title:sub(1, #title - #suffix)
      if rest:match('%S') then return rest end
    end
  end
  return nil
end

function Meta(meta)
  local changed = false
  -- A <title> that is only the page's own file name is what the run
  -- writes for a page with no title; read back, it isn't one.
  local file = (PANDOC_STATE.input_files[1] or ''):match('([^/\\]+)$') or ''
  local stem = file:gsub('%.x?html?$', '')
  if meta.title and stem ~= '' and pandoc.utils.stringify(meta.title) == stem then
    meta.title = nil
    return meta
  end
  if meta.title then
    local shorter = without_book_title(pandoc.utils.stringify(meta.title))
    if shorter then
      meta.title = pandoc.MetaString(shorter)
      changed = true
    end
  end
  for key, value in pairs(title_block_fields()) do
    if meta[key] == nil then
      meta[key] = value
      changed = true
    end
  end
  return changed and meta or nil
end


-- htmlrepair.py's mark on a heading the page gave no id, which the reader
-- gave one from its words; see figures-and-tables.lua's make_ids_unique.
-- Off a heading given an id of the page's own here.
local AUTO_ID = 'ti-auto-id'

local function open_up(div)
  local blocks = pandoc.List(div.content)
  if div.identifier ~= '' then
    local first = blocks[1]
    if first and first.t == 'Header' and first.identifier == '' then
      first.identifier = div.identifier
      first.attributes[AUTO_ID] = nil
    else
      blocks:insert(1, pandoc.Div({}, pandoc.Attr(div.identifier,
                                                  { 'anchor' })))
    end
  end
  return blocks
end

function Image(img)
  if drop_obsolete(img) then return img end
end

function Link(link)
  if drop_obsolete(link) then return link end
end

-- A span set on a line of its own, by the last display its style gives:
-- the display, where it is one, taken out of the style.
local BLOCK_DISPLAY = { block = true, flex = true, grid = true, table = true,
                        ['list-item'] = true, ['flow-root'] = true }
local function own_line(span)
  local style = span.attributes.style
  if not style then return false end
  local value
  for found in (';' .. style:lower()):gmatch(';%s*display%s*:%s*([%a-]+)') do
    value = found
  end
  if not (value and BLOCK_DISPLAY[value]) then return false end
  local kept = (';' .. style):gsub(';%s*[Dd][Ii][Ss][Pp][Ll][Aa][Yy]%s*:[^;]*', '')
  kept = kept:gsub('^;%s*', '')
  span.attributes.style = kept:match('%S') and kept or nil
  return true
end

-- The mark a span set on its own line leaves on each side of it, until it
-- is known whether it's in a heading: an empty span of this class, which
-- nothing else makes.
local BREAK_CLASS = 'own-line-break'
local function break_mark()
  return pandoc.Span({}, pandoc.Attr('', { BREAK_CLASS }))
end
local function is_mark(inline)
  return inline and inline.t == 'Span' and #inline.content == 0
    and inline.identifier == '' and #inline.classes == 1
    and inline.classes[1] == BREAK_CLASS
end
local function is_space(inline)
  return inline and (inline.t == 'Space' or inline.t == 'SoftBreak')
end

-- Marks brought out of what holds them, emphasis or a link, to the list
-- they separate things in; spaces beside a mark, and a second mark, taken
-- into it. A mark against a line break is dropped.
local HOLDERS = { Strong = true, Emph = true, Underline = true, SmallCaps = true,
                  Strikeout = true, Span = true, Link = true }
function Inlines(inlines)
  local seen = false
  for _, inline in ipairs(inlines) do
    if is_mark(inline) or (HOLDERS[inline.t] and #inline.content > 0
        and (is_mark(inline.content[1]) or is_mark(inline.content[#inline.content]))) then
      seen = true
      break
    end
  end
  if not seen then return nil end
  local out = pandoc.Inlines({})
  local function add(inline)
    if is_mark(inline) then
      while is_space(out[#out]) do out:remove(#out) end
      local last = out[#out]
      if is_mark(last) or (last and last.t == 'LineBreak') then return end
      out:insert(inline)
    elseif is_space(inline) and is_mark(out[#out]) then
      return
    elseif inline.t == 'LineBreak' and is_mark(out[#out]) then
      out[#out] = inline
    else
      out:insert(inline)
    end
  end
  for _, inline in ipairs(inlines) do
    if HOLDERS[inline.t] and #inline.content > 0
        and not is_mark(inline) then
      local content = pandoc.Inlines(inline.content)
      local lead, trail = false, false
      while is_mark(content[1]) do content:remove(1); lead = true end
      while #content > 0 and is_mark(content[#content]) do
        content:remove(#content); trail = true
      end
      if lead then add(break_mark()) end
      if #content > 0 then
        inline.content = content
        add(inline)
      end
      if trail then add(break_mark()) end
    else
      add(inline)
    end
  end
  return out
end

-- Whether an inline shows anything: words, a picture, or a formula. An
-- empty span (a bar of a chart, a swatch of color) doesn't.
local function shows(inline)
  if pandoc.utils.stringify(inline):match('%S') then return true end
  local found = false
  pandoc.Inlines({ inline }):walk({
    Image = function() found = true end,
    Math = function() found = true end,
  })
  return found
end

-- What's left of the marks in a list, each made by make (given what
-- comes before it) where something shows on both sides of it since the
-- last one made, and dropped where it doesn't: at the list's ends, and
-- between empty spans.
local function marks_made(inlines, make)
  local after = {}
  after[#inlines + 1] = false
  for i = #inlines, 1, -1 do
    after[i] = after[i + 1] or (not is_mark(inlines[i]) and shows(inlines[i]))
  end
  local out, since = pandoc.Inlines({}), false
  for i, inline in ipairs(inlines) do
    if not is_mark(inline) then
      out:insert(inline)
      since = since or shows(inline)
    elseif since and after[i + 1] then
      out:extend(make(out))
      since = false
    end
  end
  return out
end

-- A heading's mark: a colon and a space between the label and the
-- words, or a space alone where what comes before already ends in a
-- mark of punctuation ("Step 1:", "Part I.").
local function heading_mark(before)
  local text = pandoc.utils.stringify(before)
  if text:match('[%.:;,!%?%-]%s*$') or text:match('\u{2013}%s*$')
      or text:match('\u{2014}%s*$') then
    return { pandoc.Space() }
  end
  return { pandoc.Str(':'), pandoc.Space() }
end

-- A heading with no text in it (an editor's leftover <h3>&nbsp;</h3>)
-- names nothing and every checker flags it; it goes, its id kept as an
-- anchor for anything that links to it. One holding an image stays.
local function blank_heading(h)
  if pandoc.utils.stringify(h.content):gsub('[%s\u{00A0}]', '') ~= '' then
    return false
  end
  local holds = false
  pandoc.Inlines(h.content):walk({
    Image = function() holds = true end,
    Math = function() holds = true end,
    Code = function() holds = true end,
    RawInline = function() holds = true end,
  })
  return not holds
end

local function empty_anchor(inline)
  return inline.t == 'Span' and inline.identifier ~= ''
    and #inline.content == 0
end

-- Whether an element says that a page of the printed book begins at it
-- (lib/pagebreaks.py).
local function page_mark(el)
  local function says(name, kind)
    local value = ' ' .. (el.attributes[name] or ''):gsub('%s', ' ') .. ' '
    return value:find(' ' .. kind .. ' ', 1, true) ~= nil
  end
  return says('epub:type', 'pagebreak') or says('role', 'doc-pagebreak')
end

-- The marks of printed pages that begin at a heading, each a block of its
-- own to go after it, where a page cut at the heading has it: taken out of
-- the heading, whose words are its entry in a table of contents, with their
-- numbers, which an anchor taken out below loses; and one made of a heading
-- that is a mark itself.
local function page_marks(h)
  local marks = pandoc.List({})
  local number = h.attributes.title or h.attributes['aria-label']
  if page_mark(h) and number then
    marks:insert(pandoc.Div({}, pandoc.Attr('', { 'pagebreak' }, {
      ['epub:type'] = 'pagebreak', role = 'doc-pagebreak', title = number })))
    for _, name in ipairs({ 'epub:type', 'role', 'title', 'aria-label' }) do
      h.attributes[name] = nil
    end
  end
  h.content = h.content:walk({ Span = function(span)
    if page_mark(span) then
      marks:insert(pandoc.Div(#span.content > 0 and { pandoc.Plain(span.content) } or {},
                              span.attr:clone()))
      return {}
    end
  end })
  return marks
end

local heading_alone

function Header(h)
  local marks = page_marks(h)
  local kept = heading_alone(h)
  if #marks == 0 then return kept end
  if kept == nil then kept = { h }
  elseif pandoc.utils.type(kept) == 'Block' then kept = { kept } end
  kept = pandoc.List(kept)
  kept:extend(marks)
  return kept
end

function heading_alone(h)
  -- A span set on a line of its own is set apart from what's beside it
  -- in a heading by a colon and a space (heading_mark), not a line
  -- break, since its words are its entry in a table of contents.
  local marked = false
  for _, inline in ipairs(h.content) do
    if is_mark(inline) then marked = true; break end
  end
  if marked then
    h.content = marks_made(h.content, heading_mark)
  end
  if blank_heading(h) then
    -- "section", "section-1": the reader's own id for a heading with no
    -- text, which nothing outside the page can have linked to.
    if h.identifier ~= '' and not h.identifier:match('^section%-?%d*$') then
      return pandoc.Div({}, pandoc.Attr(h.identifier, { 'anchor' }))
    end
    return {}
  end
  local ids = {}
  local kept = pandoc.Inlines({})
  for _, inline in ipairs(h.content) do
    if empty_anchor(inline) then ids[#ids + 1] = inline.identifier
    else kept:insert(inline) end
  end
  if #ids == 0 then return marked and h or nil end
  h.content = kept
  local before = {}
  for _, id in ipairs(ids) do
    if h.identifier == '' then
      h.identifier = id
      h.attributes[AUTO_ID] = nil
    else before[#before + 1] = pandoc.Div({}, pandoc.Attr(id, { 'anchor' })) end
  end
  before[#before + 1] = h
  return before
end

-- A formula in a span of class displaystyle is set in display style:
-- \displaystyle opens its TeX. True where the span had the class, which
-- goes.
local DISPLAY_CLASS = 'displaystyle'
local DISPLAYED = '^%s*\\displaystyle%f[^%a]'
local function display_style(span)
  if not span.classes:includes(DISPLAY_CLASS) then return false end
  span.content = span.content:walk({ Math = function(math_)
    if math_.mathtype == 'InlineMath' and not math_.text:match(DISPLAYED) then
      math_.text = '\\displaystyle ' .. math_.text
      return math_
    end
  end })
  span.classes = span.classes:filter(function(name) return name ~= DISPLAY_CLASS end)
  return true
end

-- An href on something that isn't a link: RDFa on a license statement
-- (<span href="http://purl.org/dc/dcmitype/Text" rel="dct:type">). The
-- HTML writer passes it through, and XHTML allows it on no such element.
local function span_itself(span)
  local displayed = display_style(span)
  if displayed and span.identifier == '' and #span.classes == 0
      and #span.attributes == 0 then
    return span.content
  end
  local styled_span = styled(span)
  if styled_span then return styled_span end
  local changed = drop_obsolete(span) or displayed
  if span.attributes.href then
    span.attributes.href = nil
    changed = true
  end
  return changed and span or nil
end

-- A span as span_itself makes it, and one set on a line of its own with a
-- mark on each side, which Inlines tidies, Header makes a space, and
-- Pandoc, last, a line break.
function Span(span)
  if is_mark(span) then return nil end
  local lined = own_line(span)
  local made = span_itself(span)
  if not lined then return made end
  if made == nil then made = span end
  local out = pandoc.Inlines({ break_mark() })
  if made.t == 'Span' then
    if made.identifier == '' and #made.classes == 0 and #made.attributes == 0 then
      out:extend(made.content)
    else
      out:insert(made)
    end
  else
    out:extend(made)
  end
  out:insert(break_mark())
  return out
end

function Div(div)
  if div.identifier == 'title-block-header' then return {} end
  if div.attributes.href then div.attributes.href = nil end
  drop_obsolete(div)
  if div.classes:includes('section') or div.classes:includes('header')
      or div.attributes.role == 'main' then
    return open_up(div)
  end
  if div.classes:includes('table-wrapper') and #div.content == 1
      and div.content[1].t == 'Table' then
    return div.content[1]
  end
  return nil
end

-- Dangling ARIA references, as the last step: every id has to have been
-- seen, and a handler in the same table runs before the ids settle.
local IDREFS = { 'aria-describedby', 'aria-labelledby' }

local function with_attr(handler)
  local filter = {}
  for _, name in ipairs({ 'Div', 'Span', 'Header', 'Figure', 'Table', 'Link',
                          'Image', 'Code', 'CodeBlock' }) do
    filter[name] = handler
  end
  return filter
end

local function count_h1(blocks)
  local n = 0
  pandoc.Blocks(blocks):walk({ Header = function(h)
    if h.level == 1 then n = n + 1 end
  end })
  return n
end

-- Text without the white space at either end, each end found once: the
-- pattern '^%s*(.-)%s*$' tries the rest at each character it takes, so a
-- run of spaces inside a stranger's value costs the square of its length.
local function trim(text)
  local i = text:find('%S')
  if not i then return '' end
  local j = #text
  while text:find('^%s', j) do j = j - 1 end
  return text:sub(i, j)
end

-- Whether a style gives its element a background of its own.
local function has_background(style)
  for value in (';' .. (style or '')):gmatch(';%s*[Bb][Aa][Cc][Kk][Gg][Rr][Oo][Uu][Nn][Dd][%w-]*%s*:([^;]*)') do
    local v = trim((value:lower():gsub('!%s*important', '')))
    if v ~= '' and v ~= 'none' and v ~= 'transparent' and v ~= 'initial'
        and v ~= 'inherit' and v ~= 'unset' then
      return true
    end
  end
  return false
end

-- A style without its colors: color, and background and its kind.
local function without_colors(style)
  local kept = {}
  for declaration in (style .. ';'):gmatch('([^;]*);') do
    local property = declaration:match('^%s*([%w-]+)%s*:')
    property = property and property:lower()
    if declaration:match('%S') and property ~= 'color'
        and not (property and property:match('^background')) then
      kept[#kept + 1] = trim(declaration)
    end
  end
  return table.concat(kept, '; ')
end

-- The mark a page's only h1 leaves where it was in a box with a
-- background of its own (take_h1): an empty div of this class, where the
-- page's writer puts the heading back (target-blocks.lua's title_place),
-- and every other writer drops. A div of the page's own of the class
-- loses it, so that only the lift makes one.
local TITLE_PLACE = 'own-title-place'

-- Remove the first level-1 Header inside a Div, however deep; return it.
-- Taken out of a box with a background of its own, it leaves the colors
-- it was given for that background behind: a white heading on a navy
-- banner stood white on the white page where it wasn't made the title.
-- And it leaves the mark of its place there: a banner holding a label
-- over the page's h1 held only the label, under the page's title.
local function take_h1(div, boxed)
  boxed = boxed or has_background(div.attributes.style)
  for i, block in ipairs(div.content) do
    if block.t == 'Header' and block.level == 1 then
      table.remove(div.content, i)
      if boxed then
        table.insert(div.content, i, pandoc.Div({}, pandoc.Attr('', { TITLE_PLACE })))
      end
      if boxed and block.attributes.style then
        local style = without_colors(block.attributes.style)
        block.attributes.style = style ~= '' and style or nil
      end
      return block
    elseif block.t == 'Div' then
      local found = take_h1(block, boxed)
      if found then return found end
    end
  end
  return nil
end

local function lift_h1(doc)
  if count_h1(doc.blocks) ~= 1 then return end
  for i, block in ipairs(doc.blocks) do
    if block.t == 'Header' and block.level == 1 then return end
    if block.t == 'Div' and count_h1({ block }) == 1 then
      local h1 = take_h1(block)
      if h1 then doc.blocks:insert(i, h1) end
      return
    end
  end
end

-- An id can't hold whitespace, in HTML or XHTML, but a page can carry one
-- (Scribble writes <a name="section 15">), and Pandoc keeps it: epubcheck
-- then rejects every one (RSC-005, 469 times in one book). Whitespace in
-- an id becomes a hyphen, and so does whitespace in a link's #fragment,
-- written or escaped (%20), so a link to it -- here or from another page
-- -- still finds it. A fragment is matched to an id as written where pages
-- are split and an EPUB's chapters are made, and an id holds its letters,
-- so the fragment's escaped letters are decoded too (%C3%A9 is é); an
-- escape of any other ASCII character stays as written, since decoded it
-- may not be valid in an address (a %25 decoded was a lone %), and where
-- decoding leaves no valid UTF-8, only the spaces are. A link to another
-- site, which names a scheme (https:) or a host (//example.org), is left as
-- it is: its fragment names nothing here, and a text fragment
-- (#:~:text=Now%20worth%20%242) means its spaces and escapes as written,
-- where hyphenated it matched nothing.
local function unspaced(id)
  return (id:gsub('%s+', '-'))
end

local function fix_fragment(target)
  if target:match('^%a[%w+.-]*:') or target:match('^//') then return target end
  local path, fragment = target:match('^([^#]*)#(.*)$')
  if not fragment then return target end
  local function decoded(letters)
    return (fragment:gsub('%%(%x%x)', function(hex)
      local byte = tonumber(hex, 16)
      local char = string.char(byte)
      if char:match('%s') or (letters and byte >= 0x80) then return char end
    end))
  end
  local plain = decoded(true)
  if not utf8.len(plain) then plain = decoded(false) end
  plain = unspaced(plain)
  if plain == fragment then return target end
  return path .. '#' .. plain
end

local function fix_ids(el)
  local changed = false
  local ok, id = pcall(function() return el.identifier end)
  if ok and id and id:match('%s') then
    el.identifier = unspaced(id)
    changed = true
  end
  if el.t == 'Link' then
    local target = fix_fragment(el.target)
    if target ~= el.target then
      el.target = target
      changed = true
    end
  end
  return changed and el or nil
end

-- An attribute whose name can't be one: markup broken in the source, as
-- EdTech Books' editor left `font-family:'montserrat',sans-serif;"` as a
-- name, which html5lib reads as written and the HTML writer writes back.
local function drop_bad_names(el)
  if not el.attributes then return nil end
  local bad = {}
  for name, _ in pairs(el.attributes) do
    if not name:match('^[%a_:][%w_:%.%-]*$') then bad[#bad + 1] = name end
  end
  for _, name in ipairs(bad) do el.attributes[name] = nil end
  return #bad > 0 and el or nil
end

-- A type or a role the reader was made to pass by (lib/epubtypes.py),
-- under its own name again.
local PASSED_BY = { ['ti-type'] = 'epub:type', ['ti-role'] = 'role' }
local function types_back(el)
  local changed = false
  for given, name in pairs(PASSED_BY) do
    if el.attributes and el.attributes[given] then
      el.attributes[name], el.attributes[given] = el.attributes[given], nil
      changed = true
    end
  end
  return changed and el or nil
end

local function repair_attributes(el)
  local typed = types_back(el)
  local named = drop_bad_names(typed or el) or typed
  return fix_ids(named or el) or named
end

function Pandoc(doc)
  -- What marks are left, outside a heading, are line breaks.
  doc = doc:walk({ Inlines = function(inlines)
    for _, inline in ipairs(inlines) do
      if is_mark(inline) then
        return marks_made(inlines, function() return { pandoc.LineBreak() } end)
      end
    end
  end })
  doc = doc:walk({ Inline = repair_attributes, Block = repair_attributes })
  doc = doc:walk({ Div = function(div)
    if div.classes:includes(TITLE_PLACE) then
      div.classes = div.classes:filter(function(class) return class ~= TITLE_PLACE end)
      return div
    end
  end })
  lift_h1(doc)
  if doc.meta.title and only_the_books(pandoc.utils.stringify(doc.meta.title))
      and count_h1(doc.blocks) == 1 then
    doc.meta.title = nil
  end
  local ids = {}
  doc:walk(with_attr(function(el)
    if el.identifier ~= '' then ids[el.identifier] = true end
    return nil
  end))
  return doc:walk(with_attr(function(el)
    local changed = false
    for _, name in ipairs(IDREFS) do
      local value = el.attributes[name]
      if value then
        local kept = {}
        for id in value:gmatch('%S+') do
          if ids[id] then kept[#kept + 1] = id end
        end
        local joined = table.concat(kept, ' ')
        if joined ~= value then
          el.attributes[name] = (#kept > 0) and joined or nil
          changed = true
        end
      end
    end
    return changed and el or nil
  end))
end
