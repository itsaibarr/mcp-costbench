# Vendored code

## workbench/
- Upstream: https://github.com/olly-styles/WorkBench (MIT, see `workbench/LICENSE`)
- Commit: `49c7dfd00c03d384ec59ea57374f50b766aa5613` (2026-08-18), copied verbatim without `.git`, 2026-12-06.
- Includes v2 ground truth, WorkBench Revisited results (`data/results/`) and `retro/`.
- Do not edit files here. Behaviour changes (absolute data paths, process-global sandbox state) are applied at import time by `benchmark/wb_mcp/env.py`.
- Refresh: `git clone https://github.com/olly-styles/WorkBench /tmp/wb && git -C /tmp/wb checkout 49c7dfd && rsync -a --delete --exclude .git /tmp/wb/ vendor/workbench/`
