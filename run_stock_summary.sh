#!/bin/zsh
# Local scheduling helper. Point REPO_DIR at your checkout and add a crontab
# entry, e.g. weekdays at 17:10 US Eastern:
#   10 17 * * 1-5 /path/to/usstock-tracker/run_stock_summary.sh
REPO_DIR="${REPO_DIR:-$HOME/stock/usstock-tracker}"
cd "$REPO_DIR" || exit 1

mkdir -p logs
LOG=logs/run.log

echo "=== Run started: $(date) ===" >> "$LOG"
.venv/bin/python3 stock_summary.py >> "$LOG" 2>&1
STATUS=$?
echo "=== Run finished: $(date) exit=$STATUS ===" >> "$LOG"

exit $STATUS
