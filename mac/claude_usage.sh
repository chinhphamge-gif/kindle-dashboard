#!/bin/bash
# Lấy mức dùng Claude (phiên 5 giờ + giới hạn tuần + Fable) và các phiên Claude Code gần đây,
# rồi gửi lên Apps Script để dashboard Kindle hiển thị.
# Chạy trên Mac mini (đã cài và đăng nhập Claude Code), launchd gọi 30 phút/lần (Mac ngủ thì chạy khi thức dậy).
# Lưu ý: endpoint này là endpoint nội bộ Claude Code dùng, chưa được Anthropic công bố — có thể đổi bất cứ lúc nào.

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/bin:/bin"
DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$DIR/claude_usage.log"
URL_FILE="$HOME/.kindle-dashboard-url"   # chứa DATA_URL (link Web app + ?token=...), chmod 600
STAMP="$DIR/.last_refresh"
BACKOFF="$DIR/.usage_backoff"     # bị 429 thì tạm ngừng gọi mức dùng một thời gian

# Gửi tối đa 30 phút/lần: lịch launchd cũ (10 phút) vẫn gọi thì tự bỏ qua; KINDLE_FORCE=1 để chạy ngay
LAST_RUN="$DIR/.last_run"
if [ -z "$KINDLE_FORCE" ] && [ -f "$LAST_RUN" ] && [ $(( $(date +%s) - $(stat -f %m "$LAST_RUN") )) -lt 1740 ]; then
  exit 0
fi
touch "$LAST_RUN"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; tail -n 500 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; }

DATA_URL="$(cat "$URL_FILE" 2>/dev/null)"
[ -n "$DATA_URL" ] || { log "Thiếu file $URL_FILE"; exit 1; }

get_token() {
  local creds
  creds="$(security find-generic-password -s "Claude Code-credentials" -w 2>/dev/null)"
  [ -n "$creds" ] || creds="$(cat "$HOME/.claude/.credentials.json" 2>/dev/null)"
  [ -n "$creds" ] || return 1
  osascript -l JavaScript -e 'function run(a){return JSON.parse(a[0]).claudeAiOauth.accessToken}' "$creds" 2>/dev/null
}

UA="claude-code/$( (claude --version 2>/dev/null || echo 2.0.0) | awk '{print $1}')"
fetch_usage() {
  curl -s -m 20 -D "$DIR/.last_headers" -w '\n%{http_code}' \
    -H "User-Agent: $UA" \
    -H "Authorization: Bearer $1" \
    -H "anthropic-beta: oauth-2025-04-20" \
    -H "Content-Type: application/json" \
    "https://api.anthropic.com/api/oauth/usage"
}

# Các phiên Claude Code gần đây (tên việc + tóm tắt kết quả), xem recent_tasks.js
TASKS="$(osascript -l JavaScript "$DIR/recent_tasks.js" 2>>"$LOG")"
case "$TASKS" in \[*) ;; *) log "Không đọc được phiên Claude Code"; TASKS='[]' ;; esac
# Thống kê token 7 ngày từ nhật ký Claude Code trên máy (cập nhật mỗi lần chạy, kể cả khi API mức dùng lỗi)
STATS="$(osascript -l JavaScript "$DIR/recent_tasks.js" stats "$DIR/.stats_cache.json" 2>>"$LOG")"
case "$STATS" in \{*) ;; *) log "Không tính được thống kê token"; STATS='null' ;; esac
# Hạn mức Gemini: agy_statusline.js ghi file này mỗi khi Antigravity CLI (agy) chạy
GEM="$(cat "$DIR/.gemini_quota.json" 2>/dev/null)"
case "$GEM" in \{*) ;; *) GEM='null' ;; esac

CODE=""; BODY=""
TOKEN="$(get_token)" || log "Không đọc được token Claude Code (đã đăng nhập Claude Code chưa?)"
if [ -f "$BACKOFF" ] && [ "$(date +%s)" -lt "$(cat "$BACKOFF" 2>/dev/null || echo 0)" ]; then
  log "Đang tạm ngừng gọi mức dùng (bị 429) đến $(date -r "$(cat "$BACKOFF")" '+%H:%M')"
  TOKEN=""; CODE="tạm ngừng"
fi
if [ -n "$TOKEN" ]; then
  RESP="$(fetch_usage "$TOKEN")"
  CODE="${RESP##*$'\n'}"; BODY="${RESP%$'\n'*}"
fi

# Token hết hạn → chạy Claude Code 1 lệnh rất ngắn để nó tự làm mới token (tối đa 1 lần/giờ)
if [ -n "$TOKEN" ] && [ "$CODE" = "401" ]; then
  if [ ! -f "$STAMP" ] || [ $(( $(date +%s) - $(stat -f %m "$STAMP") )) -gt 3600 ]; then
    touch "$STAMP"
    CLAUDE_BIN="$(command -v claude 2>/dev/null)"
    [ -n "$CLAUDE_BIN" ] || CLAUDE_BIN="$(ls -1 "$HOME/.claude/local/claude" "$HOME/.local/bin/claude" /opt/homebrew/bin/claude /usr/local/bin/claude "$HOME"/.nvm/versions/node/*/bin/claude "$HOME/.npm-global/bin/claude" 2>/dev/null | head -1)"
    if [ -z "$CLAUDE_BIN" ]; then
      log "Token hết hạn, nhưng không tìm thấy lệnh claude để làm mới"
    else
      log "Token hết hạn, làm mới bằng $CLAUDE_BIN -p"
      OUT="$(cd "$DIR" && "$CLAUDE_BIN" -p "ok" --max-turns 1 2>&1)"; RC=$?
      log "claude -p xong (rc=$RC) $(printf '%s' "$OUT" | tr -d '\n' | cut -c1-160)"
    fi
    TOKEN="$(get_token)"
    RESP="$(fetch_usage "$TOKEN")"
    CODE="${RESP##*$'\n'}"; BODY="${RESP%$'\n'*}"
  fi
fi

if [ "$CODE" = "429" ]; then
  RA="$(grep -i '^retry-after:' "$DIR/.last_headers" 2>/dev/null | tr -dc '0-9')"
  WAIT=$(( ${RA:-0} > 1800 ? ${RA:-0} : 1800 ))          # tối thiểu 30 phút
  echo $(( $(date +%s) + WAIT )) > "$BACKOFF"
fi
if [ "$CODE" = "200" ]; then
  rm -f "$BACKOFF"
else
  [ -n "$BODY" ] && [ "$BODY" != "{}" ] && log "Phản hồi: $(echo "$BODY" | tr -d '\n' | cut -c1-200)"
  log "Lấy mức dùng thất bại (HTTP ${CODE:-không gọi được}) → chỉ gửi danh sách việc"
  BODY='{}'
fi

# gộp mức dùng + danh sách việc thành 1 JSON (Apps Script giữ nguyên mức dùng cũ nếu lần này không lấy được)
PAYLOAD="$(osascript -l JavaScript -e 'function run(a){var b={};try{b=JSON.parse(a[0])}catch(e){}b.kindle_tasks=JSON.parse(a[1]);try{var s=JSON.parse(a[2]);if(s)b.kindle_stats=s}catch(e){}try{var g=JSON.parse(a[3]);if(g)b.kindle_gemini=g}catch(e){}return JSON.stringify(b)}' "$BODY" "$TASKS" "$STATS" "$GEM" 2>>"$LOG")"
[ -n "$PAYLOAD" ] || { log "Không gộp được dữ liệu"; exit 1; }

post() { curl -s -L -m 40 -H 'Content-Type: application/json' --data "$PAYLOAD" "$DATA_URL"; }
POST="$(post)"
case "$POST" in *'"ok":true'*) ;; *) sleep 20; POST="$(post)" ;; esac      # lỗi mạng thoáng qua → thử lại 1 lần
NT="$(printf '%s' "$TASKS" | grep -o '"title"' | wc -l | tr -d ' ')"
case "$POST" in
  *'"ok":true'*) log "OK (mức dùng: HTTP $CODE, $NT việc, thống kê: $([ "$STATS" = null ] && echo không || echo có), Gemini: $([ "$GEM" = null ] && echo chưa || echo có)) $(echo "$BODY" | tr -d '\n' | cut -c1-120)" ;;
  *) log "Gửi lên Apps Script lỗi: $(echo "$POST" | cut -c1-160)" ;;
esac
