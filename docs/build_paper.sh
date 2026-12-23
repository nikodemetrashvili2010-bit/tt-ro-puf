#!/bin/sh
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0

# Build the paper from paper_draft.md, a PDF and a plain DOCX.
# Needs pandoc, XeLaTeX and the Carlito font.
set -e
cd "$(dirname "$0")"
pandoc paper_draft.md --reference-doc=paper/reference.docx -o paper/SILICON_paper.docx
tmp=$(mktemp -d)
pandoc paper_draft.md --lua-filter=paper/paper.lua --template=paper/paper.tex \
    -t latex -o "$tmp/SILICON_paper.tex"
for i in 1 2; do
    TEXINPUTS=".:" xelatex -interaction=nonstopmode -halt-on-error \
        -output-directory "$tmp" "$tmp/SILICON_paper.tex" > "$tmp/out.txt" \
        || { tail -20 "$tmp/out.txt"; exit 1; }
done
cp "$tmp/SILICON_paper.pdf" paper/SILICON_paper.pdf
grep -E 'Overfull|undefined' "$tmp/out.txt" || true
rm -r "$tmp"
