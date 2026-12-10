# PDF build

`paper.pdf` is built from `../paper.md`. Run `./build.sh`.

## Tools (all open source)

| Tool | Role | Source |
|---|---|---|
| pandoc 3.14 | Markdown to LaTeX, with the Lua filter `paper.lua` | github.com/jgm/pandoc |
| Tectonic 0.17 | XeTeX engine; fetches the TeX packages it needs | github.com/tectonic-typesetting/tectonic |
| arxiv-style | arXiv preprint layout, NeurIPS-derived (MIT). Vendored `arxiv.sty` from commit 9205146 | github.com/kourgeorge/arxiv-style |
| matplotlib | Figures 2 to 4 (`make_figures.py`) | github.com/matplotlib/matplotlib |

Fonts: TeX Gyre Termes (Times clone) for text and math, Inconsolata for code. Both come with Tectonic.

## Design checked against the reference papers

References: ReAct (arXiv 2210.03629, ICLR style), ReWOO (2305.18323, NeurIPS preprint style), LLMCompiler (2312.04511, ICML style), CodeAct (2402.01030, ICML style). Each PDF was downloaded and its pages were rendered and compared with ours.

| Element | Reference papers | This PDF |
|---|---|---|
| Page | US Letter, all four | US Letter |
| Text font | Times (Nimbus Roman) in all four, Courier-like mono | Times clone (TeX Gyre Termes), Inconsolata mono |
| Columns | 1 (ReAct, ReWOO); 2 (ICML: LLMCompiler, CodeAct) | 1, the arXiv preprint default |
| Title block | Centered title, authors below, centered "Abstract" heading, indented abstract | Same, with "A Preprint" and keywords as in arxiv-style |
| Running head | Venue line (ReAct) or short title (LLMCompiler, CodeAct); ReWOO has none | Short title, "A Preprint", page number below |
| Sections | Numbered 1, 1.1; Acknowledgements and References unnumbered | Same. Numbers come from LaTeX; the filter checks they equal the numbers written in the Markdown, so in-text references stay right |
| Run-in headings | Bold run-in paragraph heads (ReWOO, LLMCompiler) | Same (**Calls times cost per call.** etc.) |
| Tables | Caption above, "Table N:" (ReAct, CodeAct); ReWOO puts it below; rules top, mid, bottom | Caption above, booktabs rules, small type |
| Figures | Plotted charts, caption below, "Figure N:" | Figures 2 to 4 are plots drawn from the paper's data tables; Figures 1 and 5 keep their tables inside a figure float, caption below |
| Code | Monospace listings in appendices | Monospace, framed, lines wrap |
| References | Small type, one entry per paragraph; author-year in ReAct, LLMCompiler, CodeAct | Small type, author-year, hanging indent |
| Appendices | New page, lettered A, B, ...; subsections A.1 | Same |

The build never edits the Markdown. In the PDF, Figures 2 to 4 show their data as plots; the same numbers stay as tables in `paper.md`.
