-- SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
-- SPDX-License-Identifier: Apache-2.0
-- Turns paper_draft.md into the LaTeX of the paper, used by build_paper.sh.

local function tex(blocks)
  return (pandoc.write(pandoc.Pandoc(blocks), "latex"):gsub("%s+$", ""))
end
local raw = function(s) return pandoc.RawBlock("latex", s) end
local str = pandoc.utils.stringify
local width = { ["paper_die.png"] = "3.9in", ["paper_bits.png"] = "4.7in" }

local function tabular(t)
  local spec, rows = "", {}
  for i, s in ipairs(t.colspecs) do
    spec = spec .. (s[1] == pandoc.AlignRight and "r" or "l")
  end
  local function add(r, head)
    local out = {}
    for _, c in ipairs(r.cells) do
      out[#out + 1] = (head and "\\bfseries " or "") .. tex(c.contents)
    end
    rows[#rows + 1] = table.concat(out, " & ") .. " \\\\"
  end
  for _, r in ipairs(t.head.rows) do add(r, true) end
  rows[#rows] = rows[#rows] .. "[3pt]"
  for _, b in ipairs(t.bodies) do
    for _, r in ipairs(b.body) do add(r) end
  end
  return "\\begin{tabular}{" .. spec .. "}\n" .. table.concat(rows, "\n")
         .. "\n\\end{tabular}"
end

-- minus signs, ranges and degrees, which the draft types as plain ASCII
local function typeset(s)
  s = s:gsub("^%-(%d)", "\u{2212}%1"):gsub("(%d)%-(%d)", "%1\u{2013}%2")
  return s
end

local fix = {
  Inlines = function(l)
    for i, x in ipairs(l) do
      if x.t == "Str" then
        if x.text:match("^C[%.,]?$") and i > 2 and l[i - 2].t == "Str"
            and l[i - 2].text:match("^[%-\u{2212}]?%d+$") then
          l[i - 1] = pandoc.RawInline("latex", "\\,$^\\circ$")
        end
      end
    end
    for i, x in ipairs(l) do
      if x.t == "Str" and x.text:match("^https?://") then
        local url, stop = x.text:match("^(.-)(%.?)$")
        l[i] = pandoc.RawInline("latex", "\\url{" .. url .. "}" .. stop)
      elseif x.t == "Str" then
        x.text = typeset(x.text)
      end
    end
    return l
  end
}

function Pandoc(doc)
  doc = doc:walk(fix)
  local out, meta, bl = {}, {}, doc.blocks
  local i, refs = 1, false
  meta.title = pandoc.MetaInlines(bl[1].content)
  meta.author = pandoc.MetaInlines(bl[2].content)
  meta.place = pandoc.MetaInlines(bl[3].content)
  i = 4
  if bl[i].t == "Header" and str(bl[i]) == "Abstract" then
    meta.abstract = pandoc.MetaBlocks({ bl[i + 1] })
    i = i + 2
  end
  while i <= #bl do
    local b = bl[i]
    local text = str(b)
    if b.t == "Header" then
      local name = text:gsub("^[%d%.]+%s+", "")
      if name == "References" then
        refs = true
        out[#out + 1] = raw("\\section*{References}\n\\begin{multicols}{2}\\begin{list}{}"
          .. "{\\footnotesize\\setlength{\\leftmargin}{2.1em}"
          .. "\\setlength{\\itemindent}{-2.1em}\\setlength{\\itemsep}{2pt}"
          .. "\\setlength{\\parsep}{0pt}\\raggedright\\interlinepenalty=10000}")
      else
        out[#out + 1] = raw((b.level == 2 and "\\section{" or "\\subsection{")
          .. name .. "}")
      end
    elseif refs then
      out[#out + 1] = raw("\\item " .. tex({ b }))
    elseif b.t == "Figure" then
      local img
      b:walk({ Image = function(m) img = m end })
      local cap = tex(b.caption.long):gsub("^Fig%.[~ ]%d+%.%s+", "")
      out[#out + 1] = raw("\\begin{figure}[htbp]\n\\centering\n"
        .. "\\includegraphics[width=" .. (width[img.src:match("[^/]+$")] or "4.4in") .. "]{" .. img.src .. "}\n"
        .. "\\caption{" .. cap .. "}\n\\end{figure}")
    elseif bl[i + 1] and bl[i + 1].t == "Table" and text:match("^Table %d") then
      local cap = tex({ b }):gsub("^Table[~ ]%d+%.%s+", "")
      out[#out + 1] = raw("\\begin{table}[htbp]\n\\centering\n\\caption{" .. cap
        .. "}\n" .. tabular(bl[i + 1]) .. "\n\\end{table}")
      i = i + 1
    else
      out[#out + 1] = b
    end
    i = i + 1
  end
  if refs then out[#out + 1] = raw("\\end{list}\\end{multicols}") end
  return pandoc.Pandoc(out, pandoc.Meta(meta))
end
