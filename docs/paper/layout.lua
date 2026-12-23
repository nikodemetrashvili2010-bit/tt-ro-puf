-- SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
-- SPDX-License-Identifier: Apache-2.0
-- Figure widths and table columns for the paper, used by build_paper.sh.

local wide = {
  ["chip_block_3arm.png"] = "4.2in",
  ["placement_sweep.png"] = "3.6in",
}

function Image(im)
  im.attributes.width = wide[im.src:match("[^/]+$")] or "5.6in"
  return im
end

-- each column as wide as its longest cell, about 80 characters to a line
function Table(t)
  local n = {}
  local function row(r)
    for i, c in ipairs(r.cells) do
      n[i] = math.max(n[i] or 0, #pandoc.utils.stringify(c.contents))
    end
  end
  for _, r in ipairs(t.head.rows) do row(r) end
  for _, b in ipairs(t.bodies) do
    for _, r in ipairs(b.body) do row(r) end
  end
  for i, s in ipairs(t.colspecs) do
    t.colspecs[i] = { s[1], (n[i] + 4) / 80 }
  end
  return t
end
