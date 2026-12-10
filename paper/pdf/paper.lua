-- Pandoc Lua filter: turn paper.md into arXiv-preprint LaTeX.
-- * title and author come from metadata; the Markdown copies are dropped
-- * "## Abstract" becomes the abstract environment, plus keywords
-- * manual heading numbers are stripped and LaTeX numbers them; the filter
--   checks that LaTeX's numbers equal the manual ones so cross-references hold
-- * "# Appendices" becomes \appendix (sections lettered A, B, ...)
-- * "**Table X:** ..." paragraphs become captions above their table, keeping X
-- * "**Figure N:** ..." paragraphs become captions below the figure; Figures
--   2-4 are drawn as plots (figures/figN.pdf) instead of their data tables
-- * code blocks become line-wrapping Verbatim; references get hanging indents

local stringify = pandoc.utils.stringify

local function latex(inlines)
  return pandoc.write(pandoc.Pandoc({ pandoc.Plain(inlines) }), "latex")
end

local function raw(s) return pandoc.RawBlock("latex", s) end

local function warn(msg) io.stderr:write("paper.lua: " .. msg .. "\n") end

-- "**Table 8b:** rest" or "Table A1: rest"  ->  kind, label, rest-inlines
local function caption_parts(blk)
  if blk.t ~= "Para" then return nil end
  local c = blk.content
  local kind, label, rest
  if c[1] and c[1].t == "Strong" then
    local s = stringify(c[1])
    kind, label = s:match("^(%a+) ([%w%.]+):$")
    if kind then rest = pandoc.List({ table.unpack(c, 2) }) end
  elseif c[1] and c[1].t == "Str" and c[3] and c[3].t == "Str" then
    kind = c[1].text
    label = c[3].text:match("^([%w%.]+):$")
    if label then rest = pandoc.List({ table.unpack(c, 4) }) end
  end
  if (kind == "Table" or kind == "Figure") and label then
    while rest[1] and (rest[1].t == "Space" or rest[1].t == "SoftBreak") do rest:remove(1) end
    return kind, label, rest
  end
  return nil
end

local function only_emph(blk)
  if blk.t ~= "Para" then return false end
  for _, x in ipairs(blk.content) do
    if x.t ~= "Emph" and x.t ~= "Space" then return false end
  end
  return true
end

local function code_block(blk)
  local text = blk.text
  if text:find("\\end{Verbatim}", 1, true) then warn("code block contains \\end{Verbatim}") end
  return raw("\\begin{Verbatim}[breaklines,breakanywhere,fontsize=\\small,frame=lines,framerule=0.3pt,framesep=4pt]\n"
    .. text .. "\n\\end{Verbatim}")
end

local PLOTTED = { ["2"] = true, ["3"] = true, ["4"] = true }

-- heading numbering check
local in_appendix = false
local sec, sub = 0, 0
local LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

local function strip_number(h)
  local text = stringify(h.content)
  local manual, rest
  if h.level == 2 then
    manual, rest = text:match("^Appendix (%u)%. (.*)$")
    if not manual then manual, rest = text:match("^(%d+) (.*)$") end
  elseif h.level == 3 then
    manual, rest = text:match("^(%w+%.%d+) (.*)$")
  end
  if not manual then return nil end
  -- expected number from LaTeX's counters
  local expect
  if h.level == 2 then
    sec, sub = sec + 1, 0
    expect = in_appendix and LETTERS:sub(sec, sec) or tostring(sec)
  else
    sub = sub + 1
    expect = (in_appendix and LETTERS:sub(sec, sec) or tostring(sec)) .. "." .. sub
  end
  if manual ~= expect then warn("heading '" .. text .. "' would be numbered " .. expect) end
  -- drop the leading words that formed the number
  local n = select(2, (text:sub(1, #text - #rest)):gsub("%S+", ""))
  local c = h.content
  local i, words = 1, 0
  while i <= #c and words < n do
    if c[i].t ~= "Space" then words = words + 1 end
    i = i + 1
  end
  while c[i] and c[i].t == "Space" do i = i + 1 end
  return pandoc.List({ table.unpack(c, i) })
end


-- Column widths: pipe tables carry no width information, so pandoc splits wide
-- tables into equal columns. Size columns by their content instead: short
-- columns keep their natural width, long ones share the rest by length.
local LINE = 95 -- characters that fit across \linewidth at \small

local function ulen(s) return utf8.len(s) or #s end

function Table(t)
  local n = #t.colspecs
  local maxlen, full, word = {}, {}, {}
  for j = 1, n do maxlen[j], full[j], word[j] = 1, 1, 1 end
  local function scan(rows, header)
    for _, row in ipairs(rows) do
      local j = 1
      for _, cell in ipairs(row.cells) do
        local s = stringify(cell.contents)
        local longest = 1
        for w in s:gmatch("%S+") do longest = math.max(longest, ulen(w)) end
        if j <= n then
          maxlen[j] = math.max(maxlen[j], header and longest or ulen(s))
          full[j] = math.max(full[j], ulen(s))
          word[j] = math.max(word[j], longest)
        end
        j = j + (cell.col_span or 1)
      end
    end
  end
  scan(t.head.rows, true)
  for _, body in ipairs(t.bodies) do scan(body.body, false) end

  local total = 0
  for j = 1, n do total = total + full[j] + 3 end
  local line = LINE
  if n >= 8 then t.attr.classes:insert("wide"); line = LINE * 1.15 end
  if total <= line then
    for j = 1, n do t.colspecs[j] = { t.colspecs[j][1], nil } end
    return t
  end
  -- every column at least as wide as its longest word; the rest of the line
  -- goes to columns with long text, in proportion to how much they need
  local w, base, need = {}, 0, 0
  for j = 1, n do
    w[j] = math.min(word[j], 24) + 1
    base = base + w[j]
    need = need + math.max(0, maxlen[j] - w[j])
  end
  local extra = math.max(0, line - base)
  for j = 1, n do
    if need > 0 then w[j] = w[j] + extra * math.max(0, maxlen[j] - w[j]) / need end
  end
  local sum = 0
  for j = 1, n do sum = sum + w[j] end
  for j = 1, n do t.colspecs[j] = { t.colspecs[j][1], w[j] / sum } end
  return t
end

-- glyphs the text font lacks: set them in math
local MATHCHAR = { ["′"] = "$'$", ["∈"] = "$\\in$" }
function Str(el)
  if not (el.text:find("′", 1, true) or el.text:find("∈", 1, true)) then return nil end
  local out, buf = pandoc.List(), {}
  for _, cp in utf8.codes(el.text) do
    local ch = utf8.char(cp)
    if MATHCHAR[ch] then
      if #buf > 0 then out:insert(pandoc.Str(table.concat(buf))); buf = {} end
      out:insert(pandoc.RawInline("latex", MATHCHAR[ch]))
    else
      table.insert(buf, ch)
    end
  end
  if #buf > 0 then out:insert(pandoc.Str(table.concat(buf))) end
  return out
end

-- a caption-less table as a non-breaking tabular, for use inside a figure float
local function cell_latex(cell)
  return (pandoc.write(pandoc.Pandoc(cell.contents), "latex"):gsub("%s+$", ""):gsub("\n", " "))
end

function tabular(t)
  local n = #t.colspecs
  local spec = "@{}"
  for j = 1, n do
    local w = t.colspecs[j][2]
    if w then
      spec = spec .. string.format(">{\\raggedright\\arraybackslash}p{(\\linewidth - %d\\tabcolsep) * \\real{%.4f}}", 2 * n, w)
    else
      spec = spec .. "l"
    end
  end
  spec = spec .. "@{}"
  local function row_latex(row)
    local cells = {}
    for _, c in ipairs(row.cells) do table.insert(cells, cell_latex(c)) end
    return table.concat(cells, " & ") .. " \\\\"
  end
  local lines = { "{\\small\\setlength{\\tabcolsep}{4pt}\\renewcommand{\\arraystretch}{1.1}",
    "\\begin{tabular}{" .. spec .. "}", "\\toprule" }
  for _, r in ipairs(t.head.rows) do table.insert(lines, row_latex(r)) end
  table.insert(lines, "\\midrule")
  for _, body in ipairs(t.bodies) do
    for _, r in ipairs(body.body) do table.insert(lines, row_latex(r)) end
  end
  table.insert(lines, "\\bottomrule\n\\end{tabular}}")
  return table.concat(lines, "\n")
end

local fig_count = 0

-- tables with many columns are set one size smaller
local function emit_table(out, t)
  local font = t.attr.classes:includes("wide") and "\\def\\tablefont{\\footnotesize}" or ""
  out:insert(raw("\\begingroup\\setlength{\\tabcolsep}{4pt}" .. font))
  out:insert(t)
  out:insert(raw("\\endgroup"))
end

-- long inline code (hashes, paths) may break after punctuation and inside
-- long alphanumeric runs
local ESC = { ["\\"] = "\\textbackslash{}", ["{"] = "\\{", ["}"] = "\\}", ["$"] = "\\$",
  ["&"] = "\\&", ["#"] = "\\#", ["^"] = "\\^{}", ["_"] = "\\_", ["%"] = "\\%",
  ["~"] = "\\textasciitilde{}" }
function Code(c)
  if (utf8.len(c.text) or #c.text) <= 24 then return nil end
  local parts, run = {}, 0
  for _, cp in utf8.codes(c.text) do
    local ch = utf8.char(cp)
    table.insert(parts, ESC[ch] or ch)
    if ch:match("[%w]") then run = run + 1 else run = 0 end
    if ch:match("[/%._%-=,:]") or (run > 0 and run % 8 == 0) then
      table.insert(parts, "\\allowbreak{}")
    end
  end
  return pandoc.RawInline("latex", "\\texttt{" .. table.concat(parts) .. "}")
end

-- runs before Pandoc(), on code blocks at any depth
function CodeBlock(blk) return code_block(blk) end

function Pandoc(doc)
  local title = stringify(doc.meta.title or "")
  local author = stringify(doc.meta.author or "")
  local b = doc.blocks
  local out = pandoc.List()
  local i = 1
  local in_refs = false

  local function close_refs()
    if in_refs then out:insert(raw("\\endgroup")); in_refs = false end
  end

  while i <= #b do
    local blk = b[i]
    local kind, label, rest = caption_parts(blk)

    if blk.t == "Header" and blk.level == 1 and stringify(blk.content) == title then
      i = i + 1
    elseif blk.t == "Para" and stringify(blk.content) == author then
      i = i + 1
    elseif blk.t == "HorizontalRule" then
      i = i + 1

    elseif blk.t == "Header" and stringify(blk.content) == "Abstract" then
      out:insert(raw("\\begin{abstract}"))
      i = i + 1
      while i <= #b and b[i].t ~= "Header" do out:insert(b[i]); i = i + 1 end
      out:insert(raw("\\end{abstract}"))
      if doc.meta.keywords then
        local kws = {}
        for _, k in ipairs(doc.meta.keywords) do table.insert(kws, stringify(k)) end
        out:insert(raw("\\keywords{" .. table.concat(kws, " \\and ") .. "}"))
      end

    elseif blk.t == "Header" and blk.level == 1 and stringify(blk.content) == "Appendices" then
      close_refs()
      in_appendix, sec, sub = true, 0, 0
      out:insert(raw("\\clearpage\n\\appendix\n\\section*{Appendices}\n\\addcontentsline{toc}{section}{Appendices}"))
      i = i + 1

    elseif blk.t == "Header" then
      close_refs()
      local name = stringify(blk.content)
      local stripped = strip_number(blk)
      local h = blk:clone()
      h.level = math.max(1, blk.level - 1)
      if stripped then
        h.content = stripped
      else
        h.classes:insert("unnumbered")
      end
      out:insert(h)
      if name == "References" then
        out:insert(raw("\\begingroup\\small\\setlength{\\parskip}{3pt plus 1pt}"))
        in_refs = true
      end
      i = i + 1

    elseif kind == "Table" and b[i + 1] and b[i + 1].t == "Table" then
      local t = b[i + 1]
      t.caption = { long = { pandoc.Plain(rest) } }
      out:insert(raw("\\renewcommand{\\thetable}{" .. label .. "}"))
      emit_table(out, t)
      i = i + 2

    elseif kind == "Figure" then
      fig_count = fig_count + 1
      if label ~= tostring(fig_count) then warn("Figure " .. label .. " would be numbered " .. fig_count) end
      i = i + 1
      if PLOTTED[label] then
        while b[i] and b[i].t == "Table" do i = i + 1 end -- data shown as the plot
        out:insert(raw("\\begin{figure}[htbp]\n\\centering\n\\includegraphics[width=\\linewidth]{figures/fig"
          .. label .. ".pdf}\n\\caption{" .. latex(rest) .. "}\n\\end{figure}"))
      else
        local parts = {}
        while b[i] and (b[i].t == "Table" or only_emph(b[i])
            or (b[i].t == "RawBlock" and b[i].text:match("^\\begin{Verbatim}"))) do
          local x = b[i]
          if x.t == "Table" then
            table.insert(parts, tabular(x))
          elseif x.t == "Para" then
            table.insert(parts, "\\par\\smallskip{\\small " .. latex(x.content) .. "}\\par\\smallskip")
          else
            table.insert(parts, x.text)
          end
          i = i + 1
        end
        out:insert(raw("\\begin{figure}[htbp]\n" .. table.concat(parts, "\n")
          .. "\n\\caption{" .. latex(rest) .. "}\n\\end{figure}"))
      end

    elseif blk.t == "Table" then
      emit_table(out, blk)
      i = i + 1

    elseif in_refs and blk.t == "Para" then
      local p = blk:clone()
      p.content:insert(1, pandoc.RawInline("latex", "\\noindent\\hangindent=1.5em\\hangafter=1 "))
      out:insert(p)
      i = i + 1

    else
      out:insert(blk)
      i = i + 1
    end
  end
  close_refs()
  doc.blocks = out
  return doc
end

-- Table sizing must see the original inline text, so it runs as its own pass
-- before the inline rewrites.
return {
  { Table = Table },
  { Str = Str, Code = Code, CodeBlock = CodeBlock, Pandoc = Pandoc },
}
