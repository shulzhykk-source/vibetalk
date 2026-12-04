#!/usr/bin/env bash
# Watchdog for VibeTalk. Run from cron every minute.
# Sends a Telegram message when something is wrong and when it recovers.
# Reads ONLY TELEGRAM_TOKEN and ADMIN_IDS from .env (never sources the file).
#
#   ./alert.sh          normal run (silent unless the state changes)
#   ./alert.sh --test   send a test message and exit
set -u
cd "$(dirname "$0")"

STATE_DIR=".alert-state"
mkdir -p "$STATE_DIR"

read_env() { grep -m1 "^$1=" .env | cut -d= -f2- | tr -d '"\r'; }
TOKEN=$(read_env TELEGRAM_TOKEN)
CHAT_ID=$(read_env ADMIN_IDS | cut -d, -f1 | tr -d ' ')

if [ -z "$TOKEN" ] || [ -z "$CHAT_ID" ]; then
  echo "alert.sh: TELEGRAM_TOKEN or ADMIN_IDS missing in .env" >&2
  exit 2
fi

send() {
  # The token goes through stdin (-K -) so it never shows up in `ps`.
  printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$TOKEN" |
    curl -s -m 10 -o /dev/null -K - \
      --data-urlencode "chat_id=$CHAT_ID" --data-urlencode "text=$1"
}

if [ "${1:-}" = "--test" ]; then
  send "✅ VibeTalk alerts are working ($(hostname))."
  exit 0
fi

problems=""

check_container() {
  local name=$1 status
  status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$name" 2>/dev/null || echo missing)
  case "$status" in
    healthy|running|starting) ;;            # "starting" happens during every deploy
    *) problems+="• container $name is $status"$'\n' ;;
  esac
}

check_container vibetalk
check_container vibetalk-db
check_container vibetalk-db-replica
check_container vibetalk-kids

usage=$(df --output=pcent / | tail -1 | tr -dc '0-9')
if [ "${usage:-0}" -ge 85 ]; then
  problems+="• disk is ${usage}% full"$'\n'
fi

if ! find "$HOME/backups" -name '*.sql.gz' -mmin -1560 2>/dev/null | grep -q .; then
  problems+="• no database backup in the last 26 hours"$'\n'
fi

state=$(cat "$STATE_DIR/state" 2>/dev/null || echo OK)
fails=$(cat "$STATE_DIR/fails" 2>/dev/null || echo 0)
last=$(cat "$STATE_DIR/problems" 2>/dev/null || true)

problems=${problems%$'\n'}   # drop the trailing newline so comparisons are exact

if [ -n "$problems" ]; then
  fails=$((fails + 1))
  echo "$fails" > "$STATE_DIR/fails"
  # Wait for 2 failed runs in a row (about 2 minutes) so a restart does not alarm.
  if [ "$fails" -ge 2 ] && { [ "$state" = OK ] || [ "$problems" != "$last" ]; }; then
    send "🚨 VibeTalk problem on $(hostname):"$'\n'"$problems"
    echo BAD > "$STATE_DIR/state"
    printf '%s' "$problems" > "$STATE_DIR/problems"
  fi
else
  if [ "$state" = BAD ]; then
    send "✅ VibeTalk recovered on $(hostname): all checks are OK again."
  fi
  echo OK > "$STATE_DIR/state"
  echo 0 > "$STATE_DIR/fails"
  : > "$STATE_DIR/problems"
fi
