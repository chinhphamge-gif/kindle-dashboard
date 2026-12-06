#!/bin/sh
# Vòng lặp dashboard: bật Wi-Fi → tải PNG → hiển thị bằng eips → tắt Wi-Fi → ngủ (RTC) → lặp lại.
# Được chạy nền bởi documents/Dashboard.sh. Thoát: bấm nút nguồn 1 lần (dự phòng: giữ ~40 giây để khởi động lại).
# Cách tắt giao diện, đánh thức bằng RTC dựa theo usetrmnl/trmnl-kindle (MIT).

DIR="${DASH_DIR:-/mnt/us/dashboard}"
LOG="$DIR/log.txt"
IMG="/tmp/dashboard.png"
. "$DIR/config.sh"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"
  # giữ log nhỏ
  if [ "$(wc -c < "$LOG")" -gt 200000 ]; then tail -n 300 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; fi
}

wifi() { lipc-set-prop com.lab126.cmd wirelessEnable "$1" 2>/dev/null; }

battery() {
  b=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)
  [ -n "$b" ] || b=$(lipc-get-prop com.lab126.powerd status 2>/dev/null | grep "Battery Level:" | cut -d: -f2 | tr -d '% ')
  echo "${b:-100}"
}

init() {
  log "=== Khởi động dashboard ==="
  # Tắt giao diện Kindle để icon trạng thái không vẽ đè lên ảnh và cho phép ngủ sâu.
  /etc/init.d/framework stop 2>/dev/null || {
    stop framework >/dev/null 2>&1 || initctl stop framework >/dev/null 2>&1
    stop lab126_gui >/dev/null 2>&1
  }
  initctl stop webreader >/dev/null 2>&1
  { echo powersave > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor; } 2>/dev/null
  lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
}

CURL_K=""      # chuyển thành "-k" nếu Kindle đời cũ không kiểm được chứng chỉ HTTPS (thiếu CA mới)
NET_ERR=""
LAST_SUM=""

wifi_state() { lipc-get-prop com.lab126.wifid cmState 2>/dev/null; }

net_try() {
  # 1 lần thử: lấy header của ảnh. -m 20 vì máy đời cũ bắt tay TLS chậm.
  code=$(curl -s $CURL_K -m 20 -o /dev/null -w '%{http_code}' -I "$IMAGE_URL" 2>/dev/null)
  rc=$?
  NET_ERR="curl rc=$rc http=$code wifi=$(wifi_state)"
  if [ -z "$CURL_K" ]; then
    case $rc in
      35|51|58|60|77|83|90|91)   # lỗi chứng chỉ/TLS → thử lại không kiểm chứng chỉ
        CURL_K="-k"
        log "Lỗi chứng chỉ HTTPS (curl rc=$rc) → dùng chế độ không kiểm chứng chỉ"
        return 1 ;;
    esac
  fi
  [ $rc -eq 0 ] && [ "$code" != "000" ]
}

wait_net() {
  # chờ Wi-Fi kết nối (tối đa 60 giây), rồi thử gọi máy chủ ảnh tối đa 6 lần
  i=0
  while [ $i -lt 60 ]; do
    [ "$(wifi_state)" = "CONNECTED" ] && break
    sleep 1
    i=$((i + 1))
  done
  i=0
  while [ $i -lt 6 ]; do
    net_try && return 0
    sleep 3
    i=$((i + 1))
  done
  return 1
}

fetch_and_show() {
  wifi 1
  if ! wait_net; then
    log "Không có mạng ($NET_ERR)"
    wifi 0; sleep 15; wifi 1          # thử bật lại Wi-Fi một lần
    wait_net || { log "Vẫn không có mạng ($NET_ERR)"; eips 1 1 "Khong co Wi-Fi - se thu lai sau"; return 1; }
  fi
  rm -f "$IMG"
  # thêm ?t=... để không bị bộ nhớ đệm CDN trả ảnh cũ
  code=$(curl -s $CURL_K -L -m 90 -o "$IMG" -w '%{http_code}' "$IMAGE_URL?t=$(date +%s)" 2>/dev/null)
  rc=$?
  if [ $rc -ne 0 ] || [ "$code" != "200" ] || [ ! -s "$IMG" ]; then
    log "Tải ảnh thất bại (curl rc=$rc http=$code)"
    eips 1 1 "Tai anh that bai - se thu lai sau"
    return 1
  fi
  # ảnh không đổi so với lần trước thì không vẽ lại (đỡ nháy màn hình, đỡ tốn pin)
  sum=$(md5sum "$IMG" 2>/dev/null | cut -d' ' -f1)
  if [ -n "$sum" ] && [ "$sum" = "$LAST_SUM" ]; then
    log "Ảnh chưa đổi (pin $(battery)%)"
    return 0
  fi
  LAST_SUM="$sum"
  eips -c
  sleep 1
  eips -g "$IMG"
  b=$(battery)
  if [ "$b" -lt "${LOW_BATTERY:-15}" ] 2>/dev/null; then
    eips 1 1 "PIN YEU ${b}% - HAY SAC"
  fi
  log "Đã cập nhật (pin ${b}%)"
  return 0
}

sleep_secs() {
  mins=${INTERVAL_MIN:-30}
  [ "$mins" -ge 5 ] 2>/dev/null || mins=5
  h=$(date +%H | sed 's/^0//'); h=${h:-0}
  ns=${NIGHT_START:-23}; ne=${NIGHT_END:-6}
  if [ "$ns" != "$ne" ]; then
    night=0
    if [ "$ns" -gt "$ne" ]; then { [ "$h" -ge "$ns" ] || [ "$h" -lt "$ne" ]; } && night=1
    else { [ "$h" -ge "$ns" ] && [ "$h" -lt "$ne" ]; } && night=1; fi
    if [ $night -eq 1 ]; then
      # ngủ tới giờ NIGHT_END (tính theo giờ tròn)
      left=$(( (ne - h + 24) % 24 ))
      [ $left -eq 0 ] && left=24
      until_end=$(( left * 3600 - $(date +%M | sed 's/^0//;s/^$/0/') * 60 + ${ALIGN_MIN:-0} * 60 ))
      # NIGHT_INTERVAL_MIN > 0: ban đêm vẫn dậy làm mới mỗi N phút (không quá giờ NIGHT_END)
      nim=${NIGHT_INTERVAL_MIN:-0}
      if [ "$nim" -ge 5 ] 2>/dev/null && [ $(( nim * 60 )) -lt $until_end ]; then
        echo $(( nim * 60 ))
      else
        echo $until_end
      fi
      return
    fi
  fi
  # làm mới mỗi giờ: dậy đúng phút ALIGN_MIN của giờ kế tiếp (khớp lúc ảnh mới được vẽ)
  if [ "$mins" -eq 60 ] && [ -n "$ALIGN_MIN" ]; then
    m=$(date +%M | sed 's/^0//'); m=${m:-0}; sc=$(date +%S | sed 's/^0//'); sc=${sc:-0}
    s=$(( ( (60 + ALIGN_MIN - m) % 60 ) * 60 - sc ))
    [ $s -lt 300 ] && s=$(( s + 3600 ))
    echo $s
    return
  fi
  echo $(( mins * 60 ))
}

go_to_sleep() {
  secs=$1
  [ "${WIFI_OFF_WHILE_SLEEP:-1}" = 1 ] && wifi 0
  log "Ngủ ${secs}s"
  sleep 10   # chờ màn hình vẽ xong; cũng là khoảng để dừng script nếu cần
  [ -n "$DASH_ONCE" ] && exit 0
  RTC=/sys/class/rtc/rtc1
  [ -d "$RTC" ] || RTC=/sys/class/rtc/rtc0
  wake_at=$(( $(date +%s) + secs ))
  # đặt báo thức RTC rồi ngủ sâu; nếu không được thì sleep thường
  if { echo 0 > "$RTC/wakealarm" &&
       echo "+${secs}" > "$RTC/wakealarm" &&
       echo mem > /sys/power/state; } 2>/dev/null; then
    # Tỉnh dậy sớm hơn giờ hẹn quá 60 giây = có người bấm nút nguồn → thoát dashboard
    if [ "$(date +%s)" -lt $(( wake_at - 60 )) ]; then
      exit_dashboard
    fi
  else
    sleep "$secs"
  fi
}

exit_dashboard() {
  log "Bấm nút nguồn → thoát dashboard, bật lại giao diện Kindle"
  echo 0 > "$RTC/wakealarm" 2>/dev/null
  eips -c
  eips 1 1 "Dang thoat dashboard, cho chut..."
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
  wifi 1
  /etc/init.d/framework start 2>/dev/null || {
    start lab126_gui >/dev/null 2>&1
    start framework >/dev/null 2>&1 || initctl start framework >/dev/null 2>&1
  }
  exit 0
}

init
while true; do
  if fetch_and_show; then
    go_to_sleep "$(sleep_secs)"
  else
    go_to_sleep 300   # lỗi thì 5 phút sau thử lại
  fi
done
