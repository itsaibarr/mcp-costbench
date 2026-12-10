#!/bin/sh
# Build paper.pdf from ../paper.md. Needs pandoc >= 3.8, tectonic, python3 + matplotlib.
set -e
cd "$(dirname "$0")"
python3 make_figures.py figures
pandoc ../paper.md --metadata-file=meta.yaml -f markdown+autolink_bare_uris-implicit_figures \
  --syntax-highlighting=none --lua-filter=paper.lua --template=template.tex -o paper.tex
tectonic --keep-logs paper.tex
