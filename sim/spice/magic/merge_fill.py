#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Put generated fill into a design as drawn shapes, so magic extracts it."""
import sys

import klayout.db as db

MAP = {(66, 99): (66, 20), (67, 99): (67, 20), (68, 99): (68, 20),
       (69, 99): (69, 20), (70, 99): (70, 20), (71, 99): (71, 20)}

design, fill, out = sys.argv[1:4]
ly = db.Layout()
ly.read(design)
top = ly.top_cells()[0]
fl = db.Layout()
fl.read(fill)
ftop = fl.top_cells()[0]
assert abs(ly.dbu - fl.dbu) < 1e-12
total = 0
for k in fl.layer_indexes():
    i = fl.get_info(k)
    key = (i.layer, i.datatype)
    if key not in MAP:
        print("left out %d/%d" % key)
        continue
    r = db.Region(ftop.begin_shapes_rec(k))
    dst = ly.layer(*MAP[key])
    top.shapes(dst).insert(r)
    total += r.count()
    print("%d/%d -> %d/%d  %d shapes" % (key + MAP[key] + (r.count(),)))
opt = db.SaveLayoutOptions()
opt.format = "GDS2"
ly.write(out, opt)
print("wrote", out, total, "fill shapes")
