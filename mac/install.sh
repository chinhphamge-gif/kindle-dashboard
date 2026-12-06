#!/bin/bash
# Cài job lấy mức dùng Claude trên Mac mini: chạy 30 phút/lần bằng launchd (Mac ngủ thì chờ tới khi thức).
# Cách dùng:  bash install.sh
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
# macOS chặn tác vụ chạy ngầm (launchd) đọc Desktop/Documents/Downloads,
# nên chép script ra một thư mục riêng trong thư mục nhà rồi chạy từ đó.
DIR="$HOME/kindle-dashboard-mac"
mkdir -p "$DIR"
if [ "$SRC" != "$DIR" ]; then
  cp "$SRC/claude_usage.sh" "$SRC/recent_tasks.js" "$SRC/agy_statusline.js" "$SRC/install.sh" "$DIR/"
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
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
EOF
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

# Hạn mức Gemini: khai báo agy_statusline.js làm lệnh thanh trạng thái của Antigravity CLI (agy).
# Sao lưu settings.json một lần (settings.json.truoc-kindle); không ghi đè lệnh thanh trạng thái khác nếu đã có.
AGY_DIR="$HOME/.gemini/antigravity-cli"
if [ -d "$AGY_DIR" ]; then
  AGY_SET="$AGY_DIR/settings.json"
  [ -f "$AGY_SET" ] && [ ! -f "$AGY_SET.truoc-kindle" ] && cp "$AGY_SET" "$AGY_SET.truoc-kindle"
  osascript -l JavaScript -e '
    ObjC.import("Foundation");
    function run(a) {
      var p = a[0], cmd = a[1], j = {};
      var s = $.NSString.stringWithContentsOfFileEncodingError(p, $.NSUTF8StringEncoding, null);
      var t = s ? ObjC.unwrap(s) : undefined;
      if (typeof t === "string" && t.trim()) {
        try { j = JSON.parse(t); } catch (e) { return "settings.json không phải JSON thuần — tự thêm statusLine theo README"; }
      }
      var cur = j.statusLine;
      if (cur && typeof cur === "object" && cur.command && cur.command.indexOf("agy_statusline.js") === -1)
        return "agy đã có lệnh thanh trạng thái khác — giữ nguyên, không thêm";
      j.statusLine = { type: "command", command: cmd, stack_with_default: true, enabled: true };
      $.NSString.alloc.initWithUTF8String(JSON.stringify(j, null, 2))
        .writeToFileAtomicallyEncodingError(p, true, $.NSUTF8StringEncoding, null);
      return "Đã khai báo thanh trạng thái agy → hạn mức Gemini lên Kindle (mở agy một lần để có số liệu)";
    }' "$AGY_SET" "osascript -l JavaScript $DIR/agy_statusline.js"
else
  echo "Chưa thấy Antigravity CLI (~/.gemini/antigravity-cli) — bỏ qua phần Gemini"
fi

# Mặc định KHÔNG giữ Mac thức: Mac ngủ thì ngừng gửi, thức dậy là launchd tự chạy lại và cập nhật ngay.
# Muốn giữ Mac thức (cập nhật đều 30 phút/lần): bash install.sh --giu-thuc
AWAKE="$HOME/Library/LaunchAgents/com.kindledashboard.awake.plist"
if [ "$1" != "--giu-thuc" ]; then
  if [ -f "$AWAKE" ]; then
    launchctl unload "$AWAKE" 2>/dev/null || true
    rm -f "$AWAKE"
    echo "Đã gỡ chế độ giữ Mac thức."
  fi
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
  echo "Đã bật giữ Mac thức (caffeinate -i). Tắt bằng: bash install.sh"
fi
echo "Đã cài. Chạy thử ngay:"
bash "$DIR/claude_usage.sh" || true
tail -n 3 "$DIR/claude_usage.log"
echo
echo "Nếu macOS hỏi 'security muốn truy cập Keychain' → bấm Always Allow (Luôn cho phép)."
