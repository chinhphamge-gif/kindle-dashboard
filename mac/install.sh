#!/bin/bash
# Cài job lấy mức dùng Claude trên Mac mini: chạy 10 phút/lần bằng launchd.
# Cách dùng:  bash install.sh
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
# macOS chặn tác vụ chạy ngầm (launchd) đọc Desktop/Documents/Downloads,
# nên chép script ra một thư mục riêng trong thư mục nhà rồi chạy từ đó.
DIR="$HOME/kindle-dashboard-mac"
mkdir -p "$DIR"
if [ "$SRC" != "$DIR" ]; then
  cp "$SRC/claude_usage.sh" "$SRC/recent_tasks.js" "$SRC/install.sh" "$DIR/"
fi
chmod +x "$DIR/claude_usage.sh"

if [ ! -s "$HOME/.kindle-dashboard-url" ]; then
  echo "Dán DATA_URL (link Web app Apps Script + ?token=...) rồi Enter:"
  read -r url
  printf '%s' "$url" > "$HOME/.kindle-dashboard-url"
  chmod 600 "$HOME/.kindle-dashboard-url"
fi

PLIST="$HOME/Library/LaunchAgents/com.kindledashboard.claude-usage.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.kindledashboard.claude-usage</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIR/claude_usage.sh</string></array>
  <key>StartInterval</key><integer>600</integer>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
EOF
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

# Giữ Mac không tự ngủ khi để không (màn hình vẫn tắt bình thường) để mức dùng cập nhật đều 10 phút/lần.
# Tắt: bash install.sh --cho-ngu
AWAKE="$HOME/Library/LaunchAgents/com.kindledashboard.awake.plist"
if [ "$1" = "--cho-ngu" ]; then
  launchctl unload "$AWAKE" 2>/dev/null || true
  rm -f "$AWAKE"
  echo "Đã bỏ chế độ giữ Mac thức."
else
  cat > "$AWAKE" <<PLIST_AWAKE
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.kindledashboard.awake</string>
  <key>ProgramArguments</key><array><string>/usr/bin/caffeinate</string><string>-i</string></array>
  <key>KeepAlive</key><true/>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
PLIST_AWAKE
  launchctl unload "$AWAKE" 2>/dev/null || true
  launchctl load "$AWAKE"
  echo "Đã bật giữ Mac thức (caffeinate -i). Tắt bằng: bash install.sh --cho-ngu"
fi
echo "Đã cài. Chạy thử ngay:"
bash "$DIR/claude_usage.sh" || true
tail -n 3 "$DIR/claude_usage.log"
echo
echo "Nếu macOS hỏi 'security muốn truy cập Keychain' → bấm Always Allow (Luôn cho phép)."
