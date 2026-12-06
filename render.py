#!/usr/bin/env python3
"""Vẽ dashboard lịch + todo cho Kindle Paperwhite 3 (1072x1448, xám).
Máy khác: đặt DASH_W / DASH_H đúng điểm ảnh màn hình (vd Paperwhite 11th gen: 1236 x 1648).

Dữ liệu thật (dùng trong GitHub Actions):
    GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN  (biến môi trường)
    python render.py --out _site/dashboard.png

Xem trước bằng dữ liệu mẫu:
    python render.py --sample sample.json --out preview.png
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- cấu hình
# điểm ảnh thật của màn Kindle — mặc định Paperwhite 3 (đời 7): 1072 x 1448
PW, PH = int(os.environ.get("DASH_W") or 1072), int(os.environ.get("DASH_H") or 1448)
# Phóng to toàn bộ bố cục (chữ + khoảng cách). 1.0 = cỡ gốc, 1.3 = to hơn 30%.
SCALE = float(os.environ.get("DASH_SCALE") or "1.05")
W, H = round(PW / SCALE), round(PH / SCALE)   # kích thước "logic" dùng khi bố trí
TZ = ZoneInfo(os.environ.get("DASH_TZ", "Asia/Ho_Chi_Minh"))
# Bỏ qua các lịch có tên trong danh sách này (phân tách bằng dấu phẩy)
# Bố cục (biến DASH_LAYOUT):
#   daydu  = ngày + thời tiết/AQI gọn ở đầu, Claude to (Tuần → Phiên 5 giờ | Fable), việc, lịch (mặc định)
#   lich   = ngày + thời tiết to ở đầu, Claude 2 thanh nhỏ
#   claude = bỏ đầu trang, mục Claude to ở trên cùng
TITLE = os.environ.get("DASH_TITLE") or "Claude"   # tiêu đề bố cục "claude"
LAYOUT = (os.environ.get("DASH_LAYOUT") or "daydu").strip().lower()
SKIP_CALENDARS = {s.strip() for s in os.environ.get("DASH_SKIP_CALENDARS", "").split(",") if s.strip()}

FONT_DIR = Path(__file__).parent / "fonts"
BLACK, DARK, MID, LIGHT, PALE, WHITE = 0, 60, 120, 180, 225, 255
MARGIN = round(72 / SCALE ** 0.5)   # lề tăng ít hơn chữ để không phí chỗ

THU = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for p in (FONT_DIR / f"Inter-{weight}.otf",
              Path(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if weight in ('Bold', 'SemiBold') else ''}.ttf")):
        if p.exists():
            return ImageFont.truetype(str(p), round(size * SCALE))
    return ImageFont.load_default(round(size * SCALE))


class ScaledDraw:
    """Vẽ theo toạ độ logic, tự nhân SCALE sang điểm ảnh thật (chữ vẫn nét căng)."""

    def __init__(self, img):
        self._img = img
        self._d = ImageDraw.Draw(img)

    @staticmethod
    def _xy(v):
        if isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)):
            return [(x * SCALE, y * SCALE) for x, y in v]
        return [c * SCALE for c in v]

    @staticmethod
    def _kw(kw):
        for k in ("width", "radius"):
            if k in kw:
                kw[k] = max(1, round(kw[k] * SCALE))
        return kw

    def textlength(self, text, font):
        return self._d.textlength(text, font=font) / SCALE

    def text(self, xy, text, **kw):
        self._d.text((xy[0] * SCALE, xy[1] * SCALE), text, **kw)

    def line(self, xy, **kw):
        self._d.line(self._xy(xy), **self._kw(kw))

    def polygon(self, xy, **kw):
        self._d.polygon(self._xy(xy), **self._kw(kw))

    def ellipse(self, xy, **kw):
        self._d.ellipse(self._xy(xy), **self._kw(kw))

    def rounded_rectangle(self, xy, **kw):
        self._d.rounded_rectangle(self._xy(xy), **self._kw(kw))

    def arc(self, xy, start, end, **kw):
        self._d.arc(self._xy(xy), start, end, **self._kw(kw))

    def mascot(self, name, x, y, size, anchor="lt"):
        """Dán hình PsyDuckky (assets/psyduckky/<name>.png, thang xám + alpha) vừa khung size×size.
        anchor: l/r/m theo ngang + t/b/m theo dọc. Trả về (rộng, cao) logic; (0, 0) nếu thiếu file."""
        p = Path(__file__).parent / "assets" / "psyduckky" / f"{name}.png"
        if not p.exists():
            return 0, 0
        im = Image.open(p).convert("LA")
        k = size * SCALE / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        w, h = im.width / SCALE, im.height / SCALE
        x -= {"l": 0, "m": w / 2, "r": w}[anchor[0]]
        y -= {"t": 0, "m": h / 2, "b": h}[anchor[1]]
        self._img.paste(im.getchannel("L"), (round(x * SCALE), round(y * SCALE)), im.getchannel("A"))
        return w, h


# ---------------------------------------------------------------- dữ liệu
@dataclass
class Event:
    title: str
    start: datetime | None  # None = cả ngày
    end: datetime | None
    location: str = ""
    calendar: str = ""

    @property
    def all_day(self) -> bool:
        return self.start is None


@dataclass
class Task:
    title: str
    due: date | None
    list_name: str = ""
    notes: str = ""


def _google_session():
    import requests

    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=30)
    r.raise_for_status()
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return s


def _get_all(s, url, params=None):
    params = dict(params or {})
    while True:
        r = s.get(url, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        yield from data.get("items", [])
        if not data.get("nextPageToken"):
            return
        params["pageToken"] = data["nextPageToken"]


def fetch_google(today: date) -> tuple[list[Event], list[Task]]:
    s = _google_session()
    t0 = datetime.combine(today, time.min, TZ)
    t1 = t0 + timedelta(days=2)

    events: list[Event] = []
    for cal in _get_all(s, "https://www.googleapis.com/calendar/v3/users/me/calendarList"):
        name = cal.get("summaryOverride") or cal.get("summary", "")
        if name in SKIP_CALENDARS or cal.get("selected") is False:
            continue
        for e in _get_all(s, f"https://www.googleapis.com/calendar/v3/calendars/{cal['id']}/events", {
            "timeMin": t0.isoformat(), "timeMax": t1.isoformat(),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": 100,
        }):
            if e.get("status") == "cancelled":
                continue
            if any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees", [])):
                continue
            st, en = e.get("start", {}), e.get("end", {})
            if "dateTime" in st:
                start = datetime.fromisoformat(st["dateTime"]).astimezone(TZ)
                end = datetime.fromisoformat(en["dateTime"]).astimezone(TZ)
                events.append(Event(e.get("summary", "(Không tiêu đề)"), start, end, e.get("location", ""), name))
            else:
                d0, d1 = date.fromisoformat(st["date"]), date.fromisoformat(en["date"])
                # mỗi ngày của sự kiện cả ngày -> ghi lại ngày bắt đầu bằng end=None, start=None
                for i in range((d1 - d0).days):
                    d = d0 + timedelta(days=i)
                    if today <= d <= today + timedelta(days=1):
                        ev = Event(e.get("summary", "(Không tiêu đề)"), None, None, e.get("location", ""), name)
                        ev.__dict__["day"] = d
                        events.append(ev)

    tasks: list[Task] = []
    for tl in _get_all(s, "https://tasks.googleapis.com/tasks/v1/users/@me/lists"):
        for t in _get_all(s, f"https://tasks.googleapis.com/tasks/v1/lists/{tl['id']}/tasks", {
            "showCompleted": "false", "showHidden": "false", "maxResults": 100,
        }):
            if not t.get("title", "").strip():
                continue
            due = date.fromisoformat(t["due"][:10]) if t.get("due") else None
            tasks.append(Task(t["title"].strip(), due, tl.get("title", ""), t.get("notes", "")))
    return events, tasks


def parse_payload(data: dict, today: date) -> tuple[list[Event], list[Task]]:
    """Đọc JSON từ Google Apps Script (apps_script.gs)."""
    events: list[Event] = []
    for e in data.get("events", []):
        name = e.get("calendar", "")
        if name in SKIP_CALENDARS:
            continue
        if e.get("allDay"):
            d0 = date.fromisoformat(e["startDate"])
            d1 = date.fromisoformat(e.get("endDate") or e["startDate"])
            if d1 <= d0:
                d1 = d0 + timedelta(days=1)
            d = d0
            while d < d1:
                if today <= d <= today + timedelta(days=1):
                    ev = Event(e["title"], None, None, e.get("location", ""), name)
                    ev.__dict__["day"] = d
                    events.append(ev)
                d += timedelta(days=1)
        else:
            start = datetime.fromisoformat(e["start"].replace("Z", "+00:00")).astimezone(TZ)
            end = datetime.fromisoformat(e["end"].replace("Z", "+00:00")).astimezone(TZ)
            events.append(Event(e["title"], start, end, e.get("location", ""), name))
    tasks = [Task(t["title"], date.fromisoformat(t["due"]) if t.get("due") else None,
                  t.get("list", ""), t.get("notes", "")) for t in data.get("tasks", [])]
    return events, tasks


def fetch_appscript(url: str, today: date) -> tuple[list[Event], list[Task]]:
    import requests

    r = requests.get(url, timeout=60)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise SystemExit(f"Apps Script báo lỗi: {data['error']} (kiểm tra token trong DATA_URL)")
    global CLAUDE_USAGE, CLAUDE_TASKS, CLAUDE_STATS, GEMINI
    CLAUDE_USAGE = data.get("claude")
    CLAUDE_TASKS = data.get("claude_tasks")
    CLAUDE_STATS = data.get("claude_stats")
    GEMINI = data.get("gemini")
    print("Thống kê token:", "có" if CLAUDE_STATS else "chưa có", "· Gemini:",
          f"{len((GEMINI or {}).get('quota') or {})} nhóm hạn mức" if GEMINI else "chưa có")
    # chỉ in số lượng, không in nội dung (log GitHub Actions của repo công khai ai cũng xem được)
    print("Claude Code:", len((CLAUDE_TASKS or {}).get("items") or []), "phiên")
    if CLAUDE_USAGE:
        fb = _find_fable(CLAUDE_USAGE)
        print("Fable:", f"{fb.get('utilization')}%" if fb else "không thấy trong số liệu")
    return parse_payload(data, today)


# ---------------------------------------------------------------- mức dùng Claude
CLAUDE_TASKS: dict | None = None   # {"fetched_at", "items": [{"title", "result", "project", "at"}]} — từ mac/recent_tasks.js
GEMINI: dict | None = None         # hạn mức Gemini từ thanh trạng thái Antigravity CLI (mac/agy_statusline.js)
CLAUDE_STATS: dict | None = None   # thống kê token 7 ngày từ nhật ký Claude Code trên Mac (mac/recent_tasks.js stats)
CLAUDE_USAGE: dict | None = None   # {"five_hour": {"utilization", "resets_at"}, "seven_day": {...}, "fetched_at"}
THU_NGAN = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def _reset_label(iso: str | None, now: datetime) -> str:
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    except ValueError:
        return ""
    if t.date() == now.date():
        return f"đặt lại {t:%H:%M}"
    return f"đặt lại {THU_NGAN[t.weekday()]} {t:%H:%M}"


def draw_claude(d, y: int, usage: dict, now: datetime) -> int:
    """Hai thanh: phiên 5 giờ + giới hạn tuần. Trả về y mới."""
    f_lab, f_pct, f_small = font("Bold", 24), font("Bold", 30), font("Regular", 22)
    d.text((MARGIN, y), "CLAUDE", font=f_lab, fill=BLACK)
    fetched = usage.get("fetched_at")
    if fetched:
        try:
            ft = datetime.fromisoformat(fetched.replace("Z", "+00:00")).astimezone(TZ)
            age = (now - ft).total_seconds() / 3600
            if age > 2:
                note = f"số liệu cũ, lúc {ft:%H:%M %d/%m}"
                d.text((W - MARGIN - d.textlength(note, font=f_small), y + 2), note, font=f_small, fill=MID)
        except ValueError:
            pass
    y += 38
    gap = 40
    col_w = (W - 2 * MARGIN - gap) / 2
    for i, (key, name) in enumerate((("five_hour", "Phiên hiện tại"), ("seven_day", "Tuần này"))):
        x0 = MARGIN + i * (col_w + gap)
        v = (usage.get(key) or {})
        pct = v.get("utilization")
        pct_txt = "--" if pct is None else f"{round(pct)}%"
        d.text((x0, y), name, font=font("Medium", 24), fill=DARK)
        d.text((x0 + col_w - d.textlength(pct_txt, font=f_pct), y - 4), pct_txt, font=f_pct, fill=BLACK)
        by = y + 38
        d.rounded_rectangle([x0, by, x0 + col_w, by + 16], radius=8, outline=BLACK, width=2)
        if pct:
            fill_w = max(16, col_w * min(pct, 100) / 100)
            d.rounded_rectangle([x0, by, x0 + fill_w, by + 16], radius=8, fill=BLACK)
        d.text((x0, by + 24), _reset_label(v.get("resets_at"), now), font=f_small, fill=MID)
    return y + 92


def _remaining(iso: str | None, now: datetime) -> tuple[str, datetime | None]:
    """→ ("còn 2 giờ 05 phút", thời điểm đặt lại)"""
    if not iso:
        return "", None
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    except ValueError:
        return "", None
    mins = max(0, int((t - now).total_seconds() // 60))
    days, rem = divmod(mins, 1440)
    hrs, m = divmod(rem, 60)
    if days:
        txt = f"còn {days} ngày {hrs} giờ"
    elif hrs:
        txt = f"còn {hrs} giờ {m:02d} phút"
    else:
        txt = f"còn {m} phút"
    return txt, t


def draw_claude_big(d, y: int, usage: dict | None, now: datetime) -> int:
    """Bố cục claude: Tuần này 1 khối rất to (số % gấp đôi) + hàng nhỏ Phiên 5 giờ | Fable."""
    # dòng tiêu đề: [logo.png nếu có trong repo] + TITLE
    x = MARGIN
    logo_path = next((p for p in Path(__file__).parent.iterdir() if p.name.lower() == "logo.png"), None)
    if logo_path:
        try:
            lg = Image.open(logo_path).convert("RGBA")
            lh = round(52 * SCALE)
            lg = lg.resize((max(1, round(lg.width * lh / lg.height)), lh), Image.LANCZOS)
            bg = Image.new("RGBA", lg.size, (255, 255, 255, 255))
            bg.alpha_composite(lg)
            d._img.paste(bg.convert("L"), (round(x * SCALE), round((y - 4) * SCALE)))
            x += lg.width / SCALE + 16
        except Exception as e:
            print("Không đọc được logo.png:", e)
    d.text((x, y + 22), TITLE, font=font("Bold", 42), fill=BLACK, anchor="lm")
    note, stale = "", False
    if usage and usage.get("fetched_at"):
        try:
            ft = datetime.fromisoformat(usage["fetched_at"].replace("Z", "+00:00")).astimezone(TZ)
            stale = (now - ft).total_seconds() > 7200
            note = (f"SỐ LIỆU CŨ · {ft:%H:%M %d/%m}" if stale else f"số liệu lúc {ft:%H:%M}")
        except ValueError:
            pass
    if note:
        fn = font("SemiBold" if stale else "Regular", 24)
        d.text((W - MARGIN - d.textlength(note, font=fn), y + 22), note, font=fn, fill=BLACK if stale else MID, anchor="lm")
    y += 12
    y += 48
    d.line([(MARGIN, y), (W - MARGIN, y)], fill=BLACK, width=6)
    y += 26
    if not usage:
        d.text((MARGIN, y), "Chưa có số liệu từ Mac mini.", font=font("Regular", 32), fill=MID)
        return y + 70

    week = usage.get("seven_day") or {}
    y = _claude_block(d, y, "Tuần này", week, now, timedelta(days=7), big=True)
    y += 4
    # hàng nhỏ 2 cột: Phiên 5 giờ | Fable
    gap = 44
    col_w = (W - 2 * MARGIN - gap) / 2
    fable = _find_fable(usage)
    _claude_mini(d, MARGIN, y, col_w, "Phiên 5 giờ", usage.get("five_hour") or {}, now)
    _claude_mini(d, MARGIN + col_w + gap, y, col_w, "Fable", fable, now,
                 empty="chưa có số liệu Fable")
    return y + 140


def _find_fable(usage: dict) -> dict | None:
    """Tìm mức dùng Fable. API đặt nó trong danh sách "limits" (kind weekly_scoped,
    scope.model.display_name = "Fable"); Apps Script gửi kèm bản thô trong trường "raw"."""
    key = os.environ.get("DASH_FABLE_KEY", "").strip()
    if key and isinstance(usage.get(key), dict):
        return usage[key]
    limits = usage.get("limits")
    if limits is None and usage.get("raw"):
        try:
            limits = json.loads(usage["raw"]).get("limits")
        except (ValueError, AttributeError):
            limits = None
    for lim in limits or []:
        if not isinstance(lim, dict):
            continue
        scope = lim.get("scope") or {}
        name = ((scope.get("model") or {}).get("display_name") or "") if isinstance(scope, dict) else ""
        if "fable" in name.lower():
            return {"utilization": lim.get("percent"), "resets_at": lim.get("resets_at")}
    for k, v in usage.items():
        if isinstance(v, dict) and ("fable" in k.lower() or "mythos" in k.lower()):
            return v
    return None


def _pct_text(d, x, y, pct, fp):
    """Vẽ số % với các chữ số rộng bằng nhau (thẳng cột). y = tâm dọc."""
    pct_txt = "--" if pct is None else f"{round(pct):02d}%"
    cell = max(d.textlength(c, font=fp) for c in "0123456789")
    for c in pct_txt:
        cw = d.textlength(c, font=fp)
        if c.isdigit():
            d.text((x + (cell - cw) / 2, y), c, font=fp, fill=BLACK, anchor="lm")
            x += cell
        else:
            d.text((x, y), c, font=fp, fill=BLACK, anchor="lm")
            x += cw
    return x


def _status(pct):
    return ("Thoải mái" if pct < 50 else "Vừa phải" if pct < 80
            else "Sắp chạm giới hạn" if pct < 100 else "Đã hết, chờ đặt lại")


def _claude_block(d, y, name, v, now, span, big=False, k=1.0, alert=""):
    """Khối to: số % rất to bên trái; bên phải tên + trạng thái + đặt lại; dưới là thanh dày toàn chiều ngang.
    k = hệ số thu nhỏ khối · alert = chữ cảnh báo thay cho trạng thái (vd số liệu cũ)."""
    pct = v.get("utilization")
    left, reset_at = _remaining(v.get("resets_at"), now)
    elapsed = min(max(1 - (reset_at - now) / span, 0), 1) if reset_at else None
    fp = font("Bold", 208 * k)
    x_end = _pct_text(d, MARGIN - 8 * k, y + 84 * k, pct, fp)
    rx = x_end + 34 * k
    d.text((rx, y + 14 * k), name.upper(), font=font("Bold", max(28, 34 * k)), fill=BLACK)
    if alert or pct is not None:
        status = alert or _status(pct)
        fs = font("SemiBold", max(24, 32 * k))
        if alert or pct >= 80:   # cảnh báo: chữ trắng trên nền đen
            status = fit(d, status, fs, W - MARGIN - rx - 32 * k)
            sw = d.textlength(status, font=fs)
            d.rounded_rectangle([rx, y + 60 * k, rx + sw + 32 * k, y + 106 * k], radius=23 * k, fill=BLACK)
            d.text((rx + 16 * k, y + 83 * k), status, font=fs, fill=WHITE, anchor="lm")
        else:
            d.text((rx, y + 83 * k), status, font=fs, fill=DARK, anchor="lm")
    fi = font("Medium", max(22, 26 * k))
    if reset_at:
        when = f"{reset_at:%H:%M}" if reset_at.date() == now.date() else f"{THU_NGAN[reset_at.weekday()]} {reset_at:%H:%M}"
        d.text((rx, y + 124 * k), f"đặt lại {when}", font=fi, fill=DARK, anchor="lm")
        d.text((rx, y + 158 * k), left, font=fi, fill=DARK, anchor="lm")
    y += 182 * k
    # thanh dày toàn chiều ngang
    bx0, bx1 = MARGIN, W - MARGIN
    bar_w = bx1 - bx0
    bh = round(50 * k)
    d.rounded_rectangle([bx0, y, bx1, y + bh], radius=bh // 2, outline=BLACK, width=5)
    for q in (0.25, 0.5, 0.75):
        x = bx0 + bar_w * q
        d.line([(x, y + bh * .26), (x, y + bh * .74)], fill=LIGHT, width=3)
    if pct:
        fw = max(bh, bar_w * min(pct, 100) / 100)
        d.rounded_rectangle([bx0, y, bx0 + fw, y + bh], radius=bh // 2, fill=BLACK)
    ty = y + bh + 6
    if elapsed is not None:   # ▲ thời gian đã trôi: phần đen nằm trái ▲ = đang dùng chậm hơn thời gian
        mx = bx0 + bar_w * elapsed
        d.polygon([(mx, ty), (mx - 13, ty + 18), (mx + 13, ty + 18)], fill=BLACK)
        cap = f"đã trôi {round(elapsed * 100)}% thời gian"
        fc = font("Regular", 22)
        cw = d.textlength(cap, font=fc)
        cx = mx + 20 if mx + 20 + cw <= bx1 else mx - 20 - cw
        d.text((cx, ty - 1), cap, font=fc, fill=MID)
    return ty + 34


def _claude_fetched(usage, now):
    """→ (thời điểm lấy số liệu Claude, đã cũ quá 2 giờ chưa)"""
    try:
        ft = datetime.fromisoformat(usage["fetched_at"].replace("Z", "+00:00")).astimezone(TZ)
        return ft, (now - ft).total_seconds() > 7200
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, False


def draw_claude_full(d, y, usage, now, name="Claude · tuần này"):
    """Bố cục đầy đủ: Tuần này to nhất ở trên; hàng dưới Phiên 5 giờ | Fable. Trả về y mới."""
    if not usage:
        f = font("Regular", 26)
        for ln in wrap(d, "Chưa có số liệu mức dùng. Chạy mac/install.sh trên máy Mac đã đăng nhập Claude Code (Phần 5 README).", f, W - 2 * MARGIN, 2):
            d.text((MARGIN, y), ln, font=f, fill=MID)
            y += 36
        return y + 10
    ft, stale = _claude_fetched(usage, now)
    alert = f"SỐ LIỆU CŨ · {ft:%H:%M %d/%m}" if stale else ""
    y = _claude_block(d, y, name, usage.get("seven_day") or {}, now, timedelta(days=7), k=0.8, alert=alert)
    y += 2
    gap = 44
    col_w = (W - 2 * MARGIN - gap) / 2
    _claude_mini(d, MARGIN, y, col_w, "Phiên 5 giờ", usage.get("five_hour") or {}, now)
    _claude_mini(d, MARGIN + col_w + gap, y, col_w, "Fable", _find_fable(usage), now, empty="chưa có số liệu Fable")
    return y + 122


def draw_header_compact(d, y, today, weather):
    """Đầu trang gọn: trái = thứ, ngày, âm lịch · phải = nhiệt độ, mô tả, mưa, AQI. Trả về y mới."""
    d.text((MARGIN, y - 6), THU[today.weekday()], font=font("Bold", 60), fill=BLACK)
    d.text((MARGIN, y + 70), f"{today.day} tháng {today.month}, {today.year}", font=font("SemiBold", 30), fill=DARK)
    try:
        from lunar import solar_to_lunar, year_name
        ld, lm, ly, leap = solar_to_lunar(today.day, today.month, today.year)
        d.text((MARGIN, y + 112), f"Âm lịch {ld}/{lm}{' nhuận' if leap else ''} · năm {year_name(ly)}",
               font=font("Regular", 24), fill=MID)
    except Exception as e:
        print("Không tính được âm lịch:", e)
    right = W - MARGIN
    if weather:
        ft = font("Bold", 72)
        t = f"{round(weather.temp)}°"
        tw = d.textlength(t, font=ft)
        d.text((right - tw, y - 12), t, font=ft, fill=BLACK)
        draw_icon(d, weather.icon, int(right - tw - 62), y + 32, 44)
        l1 = f"{weather.desc} · {round(weather.tmin)}–{round(weather.tmax)}° · mưa {weather.rain}%"
        fw = font("Medium", 26)
        d.text((right - d.textlength(l1, font=fw), y + 72), l1, font=fw, fill=DARK)
        if weather.aqi is not None:
            l2 = f"AQI {weather.aqi} · {aqi_label(weather.aqi)}"
            fa = font("SemiBold", 26)
            aw = d.textlength(l2, font=fa)
            if weather.aqi > 100:   # không khí kém trở lên: chữ trắng nền đen cho dễ thấy
                d.rounded_rectangle([right - aw - 28, y + 106, right, y + 144], radius=19, fill=BLACK)
                d.text((right - aw - 14, y + 125), l2, font=fa, fill=WHITE, anchor="lm")
            else:
                d.text((right - aw, y + 125), l2, font=fa, fill=DARK, anchor="lm")
    else:
        d.text((right - d.textlength("Chưa có thời tiết", font=font("Regular", 24)), y + 72), "Chưa có thời tiết",
               font=font("Regular", 24), fill=MID)
    y += 156
    d.line([(MARGIN, y), (W - MARGIN, y)], fill=BLACK, width=6)
    return y + 24


def _claude_mini(d, x0, y, w, name, v, now, empty=""):
    """Khối nhỏ trong 1 cột: tên + % · thanh mỏng · đặt lại."""
    v = v or {}
    pct = v.get("utilization")
    d.text((x0, y), name, font=font("SemiBold", 30), fill=DARK)
    fp = font("Bold", 44)
    pct_txt = "--" if pct is None else f"{round(pct)}%"
    d.text((x0 + w - d.textlength(pct_txt, font=fp), y - 8), pct_txt, font=fp, fill=BLACK)
    by, bh = y + 50, 22
    d.rounded_rectangle([x0, by, x0 + w, by + bh], radius=bh // 2, outline=BLACK, width=3)
    if pct:
        fw = max(bh, w * min(pct, 100) / 100)
        d.rounded_rectangle([x0, by, x0 + fw, by + bh], radius=bh // 2, fill=BLACK)
    left, reset_at = _remaining(v.get("resets_at"), now)
    if reset_at:
        when = f"{reset_at:%H:%M}" if reset_at.date() == now.date() else f"{THU_NGAN[reset_at.weekday()]} {reset_at:%H:%M}"
        cap = f"đặt lại {when} · {left}"
    else:
        cap = empty if pct is None else ""
    fc = font("Regular", 22)
    d.text((x0, by + bh + 10), fit(d, cap, fc, w), font=fc, fill=MID)


def _claude_foot(now):
    ft, _ = _claude_fetched(CLAUDE_USAGE, now) if CLAUDE_USAGE else (None, False)
    return f" · Claude lúc {ft:%H:%M}" if ft and LAYOUT not in ("lich", "claude") else ""


def load_sample(path: str, today: date) -> tuple[list[Event], list[Task]]:
    """Mẫu JSON: giờ dạng "HH:MM" tính theo hôm nay, "+1 HH:MM" là ngày mai; due là số ngày lệch."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))

    def parse(v):
        off = 0
        if v.startswith("+"):
            o, v = v.split(" ", 1)
            off = int(o)
        hh, mm = map(int, v.split(":"))
        return datetime.combine(today + timedelta(days=off), time(hh, mm), TZ)

    events = []
    for e in data.get("events", []):
        if "day" in e:
            ev = Event(e["title"], None, None, e.get("location", ""))
            ev.__dict__["day"] = today + timedelta(days=e["day"])
        else:
            ev = Event(e["title"], parse(e["start"]), parse(e["end"]), e.get("location", ""))
        events.append(ev)
    tasks = [Task(t["title"], today + timedelta(days=t["due"]) if t.get("due") is not None else None,
                  t.get("list", "")) for t in data.get("tasks", [])]
    return events, tasks


def event_day(e: Event) -> date:
    return e.__dict__.get("day") if e.all_day else e.start.date()


# ---------------------------------------------------------------- vẽ
def fit(d: ImageDraw.ImageDraw, text: str, f, max_w: int) -> str:
    if d.textlength(text, font=f) <= max_w:
        return text
    while text and d.textlength(text + "…", font=f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(d, text, f, max_w, max_lines=2):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit(d, lines[-1] + " …", f, max_w)
    return [fit(d, l, f, max_w) for l in lines]


# ---------------------------------------------------------------- thời tiết
LAT = float(os.environ.get("DASH_LAT", "21.0285"))   # mặc định: Hà Nội — đặt DASH_LAT/DASH_LON cho thành phố của bạn
LON = float(os.environ.get("DASH_LON", "105.8542"))

WMO = {0: ("Trời quang", "sun"), 1: ("Nắng nhẹ", "sun"), 2: ("Có mây", "partly"), 3: ("Nhiều mây", "cloud"),
       45: ("Sương mù", "fog"), 48: ("Sương mù", "fog"), 51: ("Mưa phùn", "rain"), 53: ("Mưa phùn", "rain"),
       55: ("Mưa phùn", "rain"), 61: ("Mưa nhỏ", "rain"), 63: ("Mưa vừa", "rain"), 65: ("Mưa to", "rain"),
       80: ("Mưa rào", "rain"), 81: ("Mưa rào", "rain"), 82: ("Mưa rất to", "rain"),
       95: ("Dông", "storm"), 96: ("Dông, mưa đá", "storm"), 99: ("Dông, mưa đá", "storm")}


@dataclass
class Weather:
    temp: float
    code: int
    tmin: float
    tmax: float
    rain: int            # % khả năng mưa
    aqi: int | None = None

    @property
    def desc(self):
        return WMO.get(self.code, ("", "cloud"))[0]

    @property
    def icon(self):
        return WMO.get(self.code, ("", "cloud"))[1]


def fetch_weather() -> Weather | None:
    import requests
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": LAT, "longitude": LON, "timezone": str(TZ), "forecast_days": 1,
            "current": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        }, timeout=20).json()
        w = Weather(r["current"]["temperature_2m"], r["current"]["weather_code"],
                    r["daily"]["temperature_2m_min"][0], r["daily"]["temperature_2m_max"][0],
                    r["daily"]["precipitation_probability_max"][0] or 0)
    except Exception as e:  # thời tiết lỗi thì vẫn vẽ phần còn lại
        print("Không lấy được thời tiết:", e)
        return None
    try:
        a = requests.get("https://air-quality-api.open-meteo.com/v1/air-quality", params={
            "latitude": LAT, "longitude": LON, "current": "us_aqi"}, timeout=20).json()
        w.aqi = round(a["current"]["us_aqi"])
    except Exception:
        pass
    return w


def aqi_label(v):
    for lim, name in ((50, "Tốt"), (100, "Trung bình"), (150, "Kém"), (200, "Xấu"), (300, "Rất xấu")):
        if v <= lim:
            return name
    return "Nguy hại"


def draw_icon(d, kind, cx, cy, s):
    """Icon thời tiết đơn giản, nét đen, hợp e-ink. s = bán kính cơ sở."""
    import math

    def sun(x, y, r):
        d.ellipse([x - r, y - r, x + r, y + r], outline=BLACK, width=6)
        for i in range(8):
            a = i * math.pi / 4
            d.line([(x + math.cos(a) * r * 1.45, y + math.sin(a) * r * 1.45),
                    (x + math.cos(a) * r * 1.9, y + math.sin(a) * r * 1.9)], fill=BLACK, width=6)

    def cloud(x, y, w, fill=WHITE):
        h = w * 0.55
        parts = [(x - w * .30, y + h * .05, w * .28), (x + w * .02, y - h * .25, w * .34), (x + w * .32, y + h * .08, w * .24)]
        for px, py, r in parts:  # viền
            d.ellipse([px - r - 6, py - r - 6, px + r + 6, py + r + 6], fill=BLACK)
        d.rounded_rectangle([x - w * .58 - 6, y - 6, x + w * .56 + 6, y + h * .45 + 6], radius=int(h * .3), fill=BLACK)
        for px, py, r in parts:
            d.ellipse([px - r, py - r, px + r, py + r], fill=fill)
        d.rounded_rectangle([x - w * .58, y, x + w * .56, y + h * .45], radius=int(h * .3), fill=fill)

    if kind == "sun":
        sun(cx, cy, s * .55)
    elif kind == "partly":
        sun(cx + s * .35, cy - s * .35, s * .42)
        cloud(cx - s * .1, cy + s * .1, s * 1.5)
    elif kind in ("cloud", "fog"):
        cloud(cx, cy - s * .1, s * 1.7)
        if kind == "fog":
            for i in range(3):
                d.line([(cx - s * .8, cy + s * .55 + i * 16), (cx + s * .8, cy + s * .55 + i * 16)], fill=BLACK, width=6)
    else:  # rain / storm
        cloud(cx, cy - s * .3, s * 1.7)
        if kind == "storm":
            d.polygon([(cx, cy + s * .25), (cx - s * .25, cy + s * .75), (cx, cy + s * .7),
                       (cx - s * .15, cy + s * 1.1), (cx + s * .3, cy + s * .55), (cx + s * .05, cy + s * .58)], fill=BLACK)
        else:
            for i in (-1, 0, 1):
                x = cx + i * s * .45
                d.line([(x + 8, cy + s * .35), (x - 8, cy + s * .8)], fill=BLACK, width=7)


# ---------------------------------------------------------------- vẽ
def section_title(d, y, text, right=""):
    f = font("Bold", 28)
    d.text((MARGIN, y), text.upper(), font=f, fill=BLACK)
    if right:
        fr = font("Medium", 26)
        d.text((W - MARGIN - d.textlength(right, font=fr), y + 2), right, font=fr, fill=MID)
    d.line([(MARGIN, y + 44), (W - MARGIN, y + 44)], fill=BLACK, width=3)
    return y + 62


def hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def due_tag(t: Task, today: date):
    if not t.due:
        return ""
    if t.due < today:
        return "Quá hạn"
    if t.due == today:
        return "Hôm nay"
    if t.due == today + timedelta(days=1):
        return "Ngày mai"
    return f"{t.due.day}/{t.due.month}"



# ================================================================ BỐ CỤC "claude": mức dùng + việc gần đây + danh ngôn
# Danh ngôn đổi mỗi ngày. Muốn dùng câu riêng: tạo file quotes.txt trong repo, mỗi dòng "Câu nói | Tác giả".
QUOTES = [
    ("Hành trình vạn dặm bắt đầu từ một bước chân.", "Lão Tử, Đạo Đức Kinh"),
    ("Không có việc gì khó, chỉ sợ lòng không bền. Đào núi và lấp biển, quyết chí ắt làm nên.", "Hồ Chí Minh, 1951"),
    ("Học mà không nghĩ thì mờ mịt, nghĩ mà không học thì nguy hại.", "Khổng Tử, Luận Ngữ"),
    ("Có công mài sắt, có ngày nên kim.", "Tục ngữ Việt Nam"),
    ("Đời sống của pháp luật không phải là logic, mà là kinh nghiệm.", "Oliver Wendell Holmes Jr., The Common Law, 1881"),
    ("Chúng ta là những gì ta lặp đi lặp lại. Vì thế, sự xuất sắc không phải là một hành động, mà là một thói quen.", "Will Durant, diễn giải Aristotle"),
    ("Kiến tha lâu cũng đầy tổ.", "Tục ngữ Việt Nam"),
    ("Ba người cùng đi, ắt có người là thầy ta.", "Khổng Tử, Luận Ngữ"),
    ("Bất công ở bất cứ đâu là mối đe doạ đối với công lý ở mọi nơi.", "Martin Luther King Jr., Thư từ nhà tù Birmingham, 1963"),
    ("Vì lợi ích mười năm thì phải trồng cây, vì lợi ích trăm năm thì phải trồng người.", "Hồ Chí Minh, 1958"),
    ("Nước chảy đá mòn.", "Tục ngữ Việt Nam"),
    ("Công lý không chỉ phải được thực thi, mà còn phải được thấy rõ là đang được thực thi.", "Lord Hewart, R v Sussex Justices, 1924"),
    ("Một cây làm chẳng nên non, ba cây chụm lại nên hòn núi cao.", "Ca dao Việt Nam"),
    ("Biết người biết ta, trăm trận không nguy.", "Tôn Tử, Binh pháp"),
    ("Ngọc không mài không thành đồ quý; người không học không biết đạo lý.", "Lễ Ký, thiên Học Ký"),
    ("Đi một ngày đàng, học một sàng khôn.", "Tục ngữ Việt Nam"),
    ("Thất bại là mẹ thành công.", "Tục ngữ"),
    ("Có chí thì nên.", "Tục ngữ Việt Nam"),
]


def quote_of_day(today: date) -> tuple[str, str]:
    qs = QUOTES
    custom = Path(__file__).parent / "quotes.txt"
    if custom.exists():
        rows = [l.split("|", 1) for l in custom.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        rows = [(a.strip(), b.strip()) for a, b in (r if len(r) == 2 else (r[0], "") for r in rows) if a.strip()]
        qs = rows or qs
    return qs[today.toordinal() % len(qs)]


def _ago(iso: str | None, now: datetime) -> str:
    try:
        t = datetime.fromisoformat((iso or "").replace("Z", "+00:00")).astimezone(TZ)
    except ValueError:
        return ""
    mins = int((now - t).total_seconds() // 60)
    if mins < 1:
        return "vừa xong"
    if mins < 60:
        return f"{mins} phút trước"
    if t.date() == now.date():
        return f"{mins // 60} giờ trước"
    if t.date() == now.date() - timedelta(days=1):
        return f"hôm qua {t:%H:%M}"
    if (now.date() - t.date()).days < 7:
        return f"{THU_NGAN[t.weekday()]} {t:%H:%M}"
    return f"{t.day}/{t.month}"


def _rect(d, x0, y0, x1, y1, fill):
    d.polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill=fill)


def _label(d, y, text, right=""):
    """Nhãn mục nhỏ, chữ in hoa xám + vạch mảnh. Trả về y mới."""
    f = font("Bold", 22)
    d.text((MARGIN, y), text.upper(), font=f, fill=MID)
    if right:
        fr = font("Regular", 22)
        d.text((W - MARGIN - d.textlength(right, font=fr), y), right, font=fr, fill=MID)
    d.line([(MARGIN, y + 36), (W - MARGIN, y + 36)], fill=PALE, width=2)
    return y + 54


def _draw_quote(d, y_bottom, today):
    """Khung danh ngôn ghim ở đáy: nền xám nhạt, vạch đen bên trái, PsyDuckky bên phải. Trả về y đỉnh khung."""
    text, author = quote_of_day(today)
    x0, x1 = MARGIN, W - MARGIN
    face = ("glasses", "pharaoh")[today.toordinal() % 2]
    msize = 136
    tx, pad = x0 + 40, 30
    tx1 = x1 - msize - 18          # chừa chỗ cho PsyDuckky
    fq = font("Medium", 30)
    lines = wrap(d, f"“{text}”", fq, tx1 - tx, max_lines=4)
    h = max(60 + len(lines) * 43 + (44 if author else 6) + 18, msize + 26)
    y0 = y_bottom - h
    d.rounded_rectangle([x0, y0, x1, y_bottom], radius=16, fill=236)
    _rect(d, x0 + 16, y0 + 22, x0 + 22, y_bottom - 22, BLACK)
    d.text((tx, y0 + 22), "DANH NGÔN HÔM NAY", font=font("Bold", 20), fill=MID)
    d.mascot(face, x1 - 12, y_bottom - 4, msize, anchor="rb")
    y = y0 + 58
    for ln in lines:
        d.text((tx, y), ln, font=fq, fill=BLACK)
        y += 43
    if author:
        fa = font("SemiBold", 22)
        a = fit(d, "— " + author, fa, tx1 - tx)
        d.text((tx1 - d.textlength(a, font=fa), y + 10), a, font=fa, fill=DARK)
    return y0


def _draw_tasks(d, y, limit, now):
    """Danh sách phiên Claude Code gần đây. Mỗi mục: tên việc (đậm, 1 dòng) · thời gian + dự án · 1–2 dòng kết quả."""
    data = CLAUDE_TASKS or {}
    items = data.get("items") or []
    right = ""
    try:
        ft = datetime.fromisoformat(data["fetched_at"].replace("Z", "+00:00")).astimezone(TZ)
        right = (f"SỐ LIỆU CŨ · {ft:%H:%M %d/%m}" if (now - ft).total_seconds() > 7200 else f"{len(items)} phiên gần nhất")
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    y = _label(d, y, "Việc gần đây · Claude Code", right)
    if not items:
        f = font("Regular", 26)
        msg = ("Chưa có phiên Claude Code nào được gửi lên." if CLAUDE_TASKS else
               "Chưa có dữ liệu. Chạy mac/install.sh trên Mac để gửi các phiên Claude Code lên đây.")
        aw, _ = d.mascot("astronaut", MARGIN, y + 4, 130)
        yy = y + 30
        for ln in wrap(d, msg, f, W - 2 * MARGIN - aw - 24, 3):
            d.text((MARGIN + aw + 24, yy), ln, font=f, fill=MID)
            yy += 36
        return max(yy, y + 140)
    ft_title, fm, fr = font("SemiBold", 29), font("Medium", 21), font("Regular", 24)
    tx = MARGIN + 24
    tw = W - MARGIN - tx
    TITLE_H, META_H, LINE_H, GAP = 40, 30, 32, 24
    more_h = 34

    def height(n):
        return TITLE_H + META_H + n * LINE_H

    # bố trí trước: ưu tiên hiện nhiều việc; thiếu chỗ thì rút kết quả còn 1 dòng (từ việc cũ nhất trở lên)
    wrapped = [wrap(d, it.get("result") or "", fr, tw, 2) if it.get("result") else [] for it in items]
    avail = limit - y

    def total(k, lines):
        t = sum(height(len(lines[i])) for i in range(k)) + GAP * max(0, k - 1)
        return t + (more_h + GAP if k < len(items) else 0)

    k = len(items)
    while k > 1:
        lines = [list(w) for w in wrapped]
        for i in range(k - 1, -1, -1):
            if total(k, lines) <= avail:
                break
            lines[i] = lines[i][:1]
        if total(k, lines) <= avail:
            break
        k -= 1
    else:
        lines = [list(w) for w in wrapped]
        if total(1, lines) > avail:
            lines[0] = lines[0][:1]
    if k == 1 and total(1, lines) > avail:
        lines[0] = lines[0][:1]

    for i in range(k):
        it = items[i]
        h = height(len(lines[i]))
        _rect(d, MARGIN, y + 6, MARGIN + 6, y + h - 4, BLACK if i == 0 else LIGHT)
        d.text((tx, y), fit(d, it.get("title") or "(không tên)", ft_title, tw), font=ft_title, fill=BLACK)
        meta = " · ".join(x for x in (_ago(it.get("at"), now), it.get("project") or "") if x)
        d.text((tx, y + TITLE_H), fit(d, meta, fm, tw), font=fm, fill=MID)
        yy = y + TITLE_H + META_H
        for ln in lines[i]:
            d.text((tx, yy), ln, font=fr, fill=DARK)
            yy += LINE_H
        y += h
        if i < k - 1:
            d.line([(tx, y + GAP / 2), (W - MARGIN, y + GAP / 2)], fill=PALE, width=2)
        y += GAP
    if k < len(items):
        d.text((tx, y), f"+ {len(items) - k} phiên khác", font=fm, fill=MID)
        y += more_h
    return y


def _mood(now: datetime) -> tuple[str, str]:
    """Chọn hình PsyDuckky + lời thoại theo trạng thái thực của số liệu. → (tên hình, câu)."""
    u = CLAUDE_USAGE or {}
    wk = u.get("seven_day") or {}
    pct = wk.get("utilization")
    ft, stale = _claude_fetched(u, now) if u else (None, False)
    items = (CLAUDE_TASKS or {}).get("items") or []
    done_today = 0
    for it in items:
        try:
            if datetime.fromisoformat(it["at"].replace("Z", "+00:00")).astimezone(TZ).date() == now.date():
                done_today += 1
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
    if now.hour >= 23 or now.hour < 6:
        return "sleep", "Khuya rồi. Nghỉ thôi, mai làm tiếp."
    if not u or pct is None:
        return "hero", "Chưa có số liệu mức dùng. Kiểm tra máy Mac và Claude Code nhé."
    if stale:
        return "confused", f"Số liệu dừng từ {ft:%H:%M %d/%m}. Mở Claude Code trên Mac để cập nhật."
    _, reset_at = _remaining(wk.get("resets_at"), now)
    if pct >= 100:
        when = f"{THU_NGAN[reset_at.weekday()]} {reset_at:%H:%M}" if reset_at else "kỳ sau"
        return "panic", f"Hết hạn mức tuần. Chờ đặt lại {when}."
    if pct >= 80:
        return "dizzy", "Sắp chạm trần tuần. Để dành cho việc quan trọng."
    if done_today >= 3:
        return "stars", f"Hôm nay đã xong {done_today} việc. Quá đỉnh!"
    elapsed = None
    if reset_at:
        elapsed = min(max(1 - (reset_at - now) / timedelta(days=7), 0), 1) * 100
    if elapsed is not None and pct > elapsed + 15:
        return "blanket", "Đang dùng nhanh hơn nhịp tuần. Thong thả một chút."
    if pct < 50:
        return "thumbs", "Hạn mức còn rộng. Cứ làm tiếp!"
    return "hero", "Đúng nhịp tuần. Giữ phong độ nhé!"


def _draw_hero(d, now: datetime) -> int:
    """Đầu trang: PsyDuckky bên trái, bên phải là ngày + bong bóng lời thoại. Trả về y đáy."""
    today = now.date()
    face, say = _mood(now)
    top, size = 18, 184
    d.mascot(face, MARGIN - 6, top + size / 2 + 4, size, anchor="lm")
    bx0, bx1 = MARGIN + size + 26, W - MARGIN
    # dòng nhãn + ngày
    d.text((bx0, top + 2), (TITLE + " · PsyDuckky").upper(), font=font("Bold", 20), fill=MID)
    d.text((bx0, top + 28), f"{THU[today.weekday()]}, {today.day} tháng {today.month}",
           font=font("Bold", 44), fill=BLACK)
    # bong bóng lời thoại, đuôi chỉ sang trái về phía PsyDuckky
    fs = font("SemiBold", 28)
    lines = wrap(d, say, fs, bx1 - bx0 - 44, 2)
    by0 = top + 98
    by1 = by0 + 26 + len(lines) * 38
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=22, outline=BLACK, width=4)
    ty = (by0 + by1) / 2
    d.polygon([(bx0 + 1, ty - 13), (bx0 - 24, ty + 2), (bx0 + 1, ty + 13)], fill=BLACK)
    yy = by0 + 13
    for ln in lines:
        d.text((bx0 + 22, yy), ln, font=fs, fill=BLACK)
        yy += 38
    y = max(top + size + 14, by1 + 18)
    d.line([(MARGIN, y), (W - MARGIN, y)], fill=BLACK, width=6)
    return y + 22


# ---------------------------------------------------------------- lịch sử mức dùng (để vẽ biểu đồ)
# Lưu trong bộ nhớ đệm riêng của GitHub Actions (không nằm trong repo công khai).
# Chỉ giữ SỐ LIỆU: thời điểm, % phiên 5 giờ, % tuần, giờ đặt lại; với phiên Claude Code chỉ giữ
# mã băm tên việc + thời điểm (để đếm số phiên mỗi ngày) — không lưu tên hay nội dung việc.
HIST: dict = {"u": [], "k": {}}
HIST_DAYS = 8


def _iso(t: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((t or "").replace("Z", "+00:00")).astimezone(TZ)
    except ValueError:
        return None


def hist_load(path: str | None):
    global HIST
    try:
        h = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        h = {}
    HIST = {"u": h.get("u") or [], "k": h.get("k") or {}}


def hist_update(now: datetime):
    """Thêm số liệu lần này vào lịch sử (bỏ trùng theo thời điểm lấy số liệu), cắt bớt phần quá cũ."""
    import hashlib
    u = CLAUDE_USAGE or {}
    f, w = u.get("five_hour") or {}, u.get("seven_day") or {}
    if u.get("fetched_at") and (f.get("utilization") is not None or w.get("utilization") is not None):
        row = [u["fetched_at"], f.get("utilization"), f.get("resets_at"), w.get("utilization"), w.get("resets_at")]
        if not HIST["u"] or HIST["u"][-1][0] != row[0]:
            HIST["u"].append(row)
    for it in (CLAUDE_TASKS or {}).get("items") or []:
        if it.get("at"):
            key = hashlib.sha1((it.get("title") or "").encode()).hexdigest()[:10]
            HIST["k"][key] = max(HIST["k"].get(key, ""), it["at"])
    cut = now - timedelta(days=HIST_DAYS)
    HIST["u"] = sorted((r for r in HIST["u"] if (_iso(r[0]) or cut) > cut), key=lambda r: r[0])
    HIST["k"] = {k: v for k, v in HIST["k"].items() if (_iso(v) or cut) > cut}


def hist_save(path: str | None):
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(HIST, separators=(",", ":")), encoding="utf-8")


def _points(now: datetime):
    """→ [(thời điểm, %5h, giờ đặt lại 5h, %tuần, giờ đặt lại tuần)] tới thời điểm now."""
    out = []
    for r in HIST["u"]:
        t = _iso(r[0])
        if t and t <= now + timedelta(minutes=1):
            out.append((t, r[1], _iso(r[2]), r[3], _iso(r[4])))
    return out


def _win_key(reset: datetime | None) -> int | None:
    """Gom các lần đo cùng một phiên 5 giờ: giờ đặt lại làm tròn 10 phút."""
    return round(reset.timestamp() / 600) if reset else None


def _sessions(now: datetime) -> list[dict]:
    """Các phiên 5 giờ trong lịch sử (cũ → mới): bắt đầu, kết thúc, mức cao nhất."""
    by = {}
    for t, f, fr, _, _ in _points(now):
        k = _win_key(fr)
        if k is None or f is None:
            continue
        s = by.setdefault(k, {"end": fr, "start": fr - timedelta(hours=5), "peak": 0.0, "n": 0})
        s["peak"] = max(s["peak"], f)
        s["n"] += 1
    return [by[k] for k in sorted(by)]


def _week_by_day(now: datetime, days: int = 7) -> list[tuple[date, float]]:
    """% hạn mức tuần dùng thêm trong từng ngày (cộng các bước tăng; khi tuần đặt lại thì tính từ 0)."""
    inc = {}
    prev = None
    for t, _, _, w, _ in _points(now):
        if w is None:
            continue
        if prev is not None:
            dlt = w - prev if w >= prev else w
            inc[t.date()] = inc.get(t.date(), 0) + dlt
        prev = w
    return [(now.date() - timedelta(days=i), inc.get(now.date() - timedelta(days=i), 0.0)) for i in range(days - 1, -1, -1)]


def _tasks_by_day(now: datetime, days: int = 7) -> list[tuple[date, int]]:
    cnt = {}
    for v in HIST["k"].values():
        t = _iso(v)
        if t:
            cnt[t.date()] = cnt.get(t.date(), 0) + 1
    return [(now.date() - timedelta(days=i), cnt.get(now.date() - timedelta(days=i), 0)) for i in range(days - 1, -1, -1)]


def _window(now: datetime):
    """Phiên 5 giờ đang chạy → (bắt đầu, kết thúc) hoặc None."""
    v = (CLAUDE_USAGE or {}).get("five_hour") or {}
    end = _iso(v.get("resets_at"))
    if not end or end <= now or end - now > timedelta(hours=5, minutes=5):
        return None
    return end - timedelta(hours=5), end


def screen_phase(now: datetime) -> int:
    """Chặng trong phiên 5 giờ: 0 = đầu (tổng quan), 1 = giữa (nhịp dùng), 2 = cuối (thống kê).
    Không có phiên đang chạy thì xoay vòng theo đồng hồ, mỗi màn 100 phút."""
    win = _window(now)
    if win:
        e = (now - win[0]) / (win[1] - win[0])
        return min(2, max(0, int(e * 3)))
    return int(now.timestamp() // 6000) % 3


# ---------------------------------------------------------------- các mảnh vẽ biểu đồ
SCREEN_NAMES = ("Tổng quan", "Nhịp dùng", "Thống kê")


def _dashed(d, p0, p1, fill, width=3, dash=14, gap=10):
    (x0, y0), (x1, y1) = p0, p1
    L = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if L == 0:
        return
    t = 0.0
    while t < L:
        a, b = t / L, min(t + dash, L) / L
        d.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a), (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)], fill=fill, width=width)
        t += dash + gap


def _fmt_dur(td: timedelta) -> str:
    m = max(0, int(td.total_seconds() // 60))
    return f"{m // 60} giờ {m % 60:02d} phút" if m >= 60 else f"{m} phút"


def _when(t: datetime, now: datetime) -> str:
    return f"{t:%H:%M}" if t.date() == now.date() else f"{THU_NGAN[t.weekday()]} {t:%H:%M}"


def _phase_strip(d, y, now, phase):
    """Dải chặng: phiên 5 giờ hiện tại chia 3 chặng, chặng đang hiện tô đen, ▼ = bây giờ."""
    win = _window(now)
    fl, fr = font("Bold", 22), font("SemiBold", 22)
    left = (f"PHIÊN 5 GIỜ · {win[0]:%H:%M} → {win[1]:%H:%M}" if win else "CHƯA CÓ PHIÊN 5 GIỜ ĐANG CHẠY")
    d.text((MARGIN, y), left, font=fl, fill=BLACK)
    right = f"MÀN {phase + 1}/3 · {SCREEN_NAMES[phase].upper()}"
    rw = d.textlength(right, font=fr)
    d.text((W - MARGIN - rw, y), right, font=fr, fill=DARK)
    if _active(now):   # chip đen "đang làm việc" khi Claude Code trên Mac vừa chạy
        fc = font("Bold", 17)
        lt = _iso((CLAUDE_STATS or {}).get("last"))
        chip = f"● CLAUDE CODE {lt:%H:%M}" if lt else "● CLAUDE CODE"
        cx0 = MARGIN + d.textlength(left, font=fl) + 14
        cw = d.textlength(chip, font=fc) + 22
        if cx0 + cw < W - MARGIN - rw - 12:
            d.rounded_rectangle([cx0, y - 1, cx0 + cw, y + 27], radius=14, fill=BLACK)
            d.text((cx0 + 11, y + 13), chip, font=fc, fill=WHITE, anchor="lm")
    y += 46
    x0, x1, gap, bh = MARGIN, W - MARGIN, 10, 26
    sw = (x1 - x0 - 2 * gap) / 3
    fs = font("SemiBold", 19)
    for i in range(3):
        sx = x0 + i * (sw + gap)
        if i == phase:
            d.rounded_rectangle([sx, y, sx + sw, y + bh], radius=8, fill=BLACK)
            col = WHITE
        else:
            d.rounded_rectangle([sx, y, sx + sw, y + bh], radius=8, outline=LIGHT, width=2)
            col = MID
        if win:
            a = win[0] + (win[1] - win[0]) * i / 3
            b = win[0] + (win[1] - win[0]) * (i + 1) / 3
            cap = f"{i + 1}. {SCREEN_NAMES[i]} · {a:%H:%M}–{b:%H:%M}"
        else:
            cap = f"{i + 1}. {SCREEN_NAMES[i]}"
        d.text((sx + sw / 2, y + bh / 2), fit(d, cap, fs, sw - 12), font=fs, fill=col, anchor="mm")
    if win:
        mx = x0 + (x1 - x0) * min(max((now - win[0]) / (win[1] - win[0]), 0), 1)
        d.polygon([(mx - 11, y - 14), (mx + 11, y - 14), (mx, y - 1)], fill=BLACK)
    return y + bh + 22


def _donut(d, cx, cy, r, pct, title, sub, thick=30):
    """Vòng đo: vòng nền xám mảnh, phần đã dùng đen dày; số % to ở giữa."""
    box = [cx - r, cy - r, cx + r, cy + r]
    d.ellipse([cx - r + thick / 2 - 2, cy - r + thick / 2 - 2, cx + r - thick / 2 + 2, cy + r - thick / 2 + 2],
              outline=PALE, width=thick - 8)
    if pct:
        d.arc(box, -90, -90 + 360 * min(pct, 100) / 100, fill=BLACK, width=thick)
    for q in range(4):   # vạch 0/25/50/75%
        import math
        a = math.radians(-90 + 90 * q)
        d.line([(cx + (r + 6) * math.cos(a), cy + (r + 6) * math.sin(a)),
                (cx + (r + 18) * math.cos(a), cy + (r + 18) * math.sin(a))], fill=MID, width=3)
    txt = "--" if pct is None else f"{round(pct)}%"
    d.text((cx, cy - 8), txt, font=font("Bold", 50), fill=BLACK, anchor="mm")
    d.text((cx, cy + 40), title.upper(), font=font("Bold", 18), fill=MID, anchor="mm")
    fs = font("Medium", 22)
    for i, ln in enumerate(sub):
        d.text((cx, cy + r + 34 + i * 30), ln, font=fs, fill=DARK, anchor="mm")


def _stat_row(d, y, stats, h=80):
    """Hàng ô số: [(số, chú thích)], số to đậm trên, chú thích nhỏ dưới, vạch ngăn mảnh."""
    n = len(stats)
    cw = (W - 2 * MARGIN) / n
    fv, fc = font("Bold", 40), font("Regular", 20)
    for i, (val, cap) in enumerate(stats):
        x = MARGIN + i * cw
        if i:
            d.line([(x, y + 8), (x, y + h - 10)], fill=PALE, width=2)
        pad = 0 if i == 0 else 18
        d.text((x + pad, y + 4), fit(d, val, fv, cw - pad - 8), font=fv, fill=BLACK)
        d.text((x + pad, y + 52), fit(d, cap, fc, cw - pad - 8), font=fc, fill=MID)
    return y + h


def _line_chart(d, x0, y0, x1, y1, series, t0, t1, now, xlabels, pace=True, proj=None, ymax=100, bars=None):
    """Biểu đồ đường 0–100%: lưới 25/50/75, đường thật đen dày, nhịp đều (chéo nét đứt xám),
    dự báo (nét đứt đen) tới cuối kỳ, vạch dọc = bây giờ."""
    fy = font("Regular", 18)
    for q in (0, 25, 50, 75, 100):
        yy = y1 - (y1 - y0) * q / ymax
        d.line([(x0, yy), (x1, yy)], fill=PALE if q not in (0, 100) else LIGHT, width=2)
        d.text((x0 - 8, yy), f"{q}", font=fy, fill=MID, anchor="rm")
    span = (t1 - t0).total_seconds()

    def X(t):
        return x0 + (x1 - x0) * min(max((t - t0).total_seconds() / span, 0), 1)

    def Y(v):
        return y1 - (y1 - y0) * min(max(v, 0), ymax) / ymax

    if bars:   # cột xám nhạt phía sau: token mỗi giờ (cao nhất = 45% chiều cao biểu đồ)
        bmax = max([v for _, _, v in bars] + [1])
        fb = font("SemiBold", 17)
        for a, b, v in bars:
            if v <= 0 or b <= t0 or a >= t1:
                continue
            bx0, bx1 = X(max(a, t0)) + 3, X(min(b, t1)) - 3
            if bx1 - bx0 < 4:
                continue
            bh = (y1 - y0) * 0.45 * v / bmax
            _rect(d, bx0, y1 - bh, bx1, y1 - 1, 212)
            if bx1 - bx0 > 44 and bh > 24:
                d.text(((bx0 + bx1) / 2, y1 - bh + 4), _fmt_tok(v, True), font=fb, fill=DARK, anchor="ma")
    if pace:
        _dashed(d, (x0, y1), (x1, y0), fill=LIGHT, width=3)
    nx = X(now)
    _dashed(d, (nx, y0 - 4), (nx, y1), fill=MID, width=2, dash=6, gap=6)
    pts = [(X(t), Y(v)) for t, v in series if v is not None and t0 <= t <= t1 + timedelta(minutes=5)]
    if proj is not None and pts:
        _dashed(d, pts[-1], (x1, Y(proj)), fill=BLACK, width=4, dash=10, gap=8)
        d.ellipse([x1 - 7, Y(proj) - 7, x1 + 7, Y(proj) + 7], outline=BLACK, width=3, fill=WHITE)
    if len(pts) >= 2:
        d.line(pts, fill=BLACK, width=6)
    if pts:
        px, py = pts[-1]
        d.ellipse([px - 10, py - 10, px + 10, py + 10], fill=BLACK)
    fx = font("Medium", 19)
    for t, lab in xlabels:
        d.text((X(t), y1 + 8), lab, font=fx, fill=MID, anchor="ma")
    return y1 + 34


def _bar_chart(d, x0, y0, x1, y1, bars, fmt=lambda v: f"{round(v)}", vmax=None, hi=None, empty_h=3):
    """Cột dọc: [(nhãn, giá trị)]. Số trên đầu cột, nhãn dưới chân. hi = chỉ số cột tô đen (còn lại xám đậm)."""
    n = len(bars)
    if not n:
        return y1
    vmax = vmax or max([v for _, v in bars] + [1])
    slot = (x1 - x0) / n
    bw = min(slot * 0.62, 90)
    fv, fl = font("Bold", 22), font("Medium", 18)
    d.line([(x0, y1), (x1, y1)], fill=BLACK, width=3)
    for i, (lab, v) in enumerate(bars):
        cx = x0 + slot * (i + 0.5)
        h = (y1 - y0 - 30) * min(v, vmax) / vmax if vmax else 0
        col = BLACK if hi is None or i == hi else 110
        if v > 0:
            d.rounded_rectangle([cx - bw / 2, y1 - max(h, 6), cx + bw / 2, y1], radius=6, fill=col)
        else:
            d.line([(cx - bw / 2, y1 - empty_h), (cx + bw / 2, y1 - empty_h)], fill=LIGHT, width=3)
        d.text((cx, y1 - max(h, 6) - 6), fmt(v), font=fv, fill=BLACK, anchor="mb")
        for j, ln in enumerate(str(lab).split("\n")):
            d.text((cx, y1 + 8 + j * 22), ln, font=fl, fill=MID if j else DARK, anchor="ma")
    return y1 + 8 + 22 * max(len(str(l).split("\n")) for l, _ in bars) + 6


GEMINI_NAMES = {"gemini-weekly": "Gemini · tuần", "gemini-5h": "Gemini · 5 giờ", "gemini-daily": "Gemini · ngày",
                "3p-weekly": "Mô hình khác · tuần", "3p-5h": "Mô hình khác · 5 giờ"}


def _gemini_name(k: str) -> str:
    if k in GEMINI_NAMES:
        return GEMINI_NAMES[k]
    t = k.replace("-", " ").replace("_", " ")
    t = t.replace("weekly", "· tuần").replace("5h", "· 5 giờ").replace("daily", "· ngày")
    return t[:1].upper() + t[1:]


def _gemini_block(d, y, now, limit):
    """Hạn mức Gemini (Antigravity CLI): mỗi nhóm một thanh ngang % đã dùng + giờ đặt lại."""
    g = GEMINI or {}
    at = _iso(g.get("at"))
    right = ""
    if at:
        old = (now - at).total_seconds() > 6 * 3600
        right = ("SỐ LIỆU CŨ · " if old else "đo lúc ") + (_when(at, now) if at.date() != now.date() else f"{at:%H:%M}")
    y = _label(d, y, "Gemini · Antigravity", right)
    q = g.get("quota") or {}
    rows = []
    for k, v in q.items():
        if not isinstance(v, dict):
            continue
        rows.append((0 if "remaining_fraction" in v else 1, k, v))
    rows.sort(key=lambda r: (r[0], 0 if r[1].startswith("gemini") else 1, r[1]))
    if not rows:
        f = font("Regular", 22)
        d.text((MARGIN, y + 2), "Chưa có số liệu — chạy agy một lần sau khi cài (install.sh trên Mac).", font=f, fill=MID)
        return y + 44
    fl, fv, fr = font("SemiBold", 22), font("Bold", 24), font("Regular", 19)
    lw, vw = 238, 92
    bx0, bx1 = MARGIN + lw, W - MARGIN - vw - 176
    for _, k, v in rows[:4]:
        if y + 38 > limit:
            break
        d.text((MARGIN, y + 4), fit(d, _gemini_name(k), fl, lw - 12), font=fl, fill=BLACK)
        rt = _iso(v.get("reset_time"))
        if v.get("disabled"):
            d.text((bx0, y + 6), "tạm tắt", font=fr, fill=MID)
        elif "remaining_fraction" in v:
            used = max(0.0, min(1.0, 1 - float(v["remaining_fraction"]))) * 100
            _rect(d, bx0, y + 8, bx1, y + 30, PALE)
            if used > 0:
                _rect(d, bx0, y + 8, bx0 + (bx1 - bx0) * used / 100, y + 30, BLACK)
            d.text((bx1 + 14, y + 2), f"{round(used)}%", font=fv, fill=BLACK)
        elif "remaining_amount" in v:
            d.text((bx0, y + 4), f"còn {v['remaining_amount']:g}", font=fv, fill=BLACK)
        if rt:
            txt = f"đặt lại {_when(rt, now)}"
            d.text((W - MARGIN - d.textlength(txt, font=fr), y + 6), txt, font=fr, fill=MID)
        y += 40
    info = []
    if g.get("model"):
        info.append(str(g["model"]))
    if g.get("session_in") is not None or g.get("session_out") is not None:
        info.append(f"phiên gần nhất {_fmt_tok((g.get('session_in') or 0) + (g.get('session_out') or 0))} token")
    if info and y + 26 <= limit:
        d.text((MARGIN, y), fit(d, " · ".join(info), font("Regular", 19), W - 2 * MARGIN), font=font("Regular", 19), fill=MID)
        y += 28
    return y + 4


def _model_mix(d, y, now):
    """Thanh xếp chồng: tỉ lệ token theo mô hình trong 7 ngày (Opus / Sonnet / Haiku / Fable ...)."""
    models = (CLAUDE_STATS or {}).get("models") or {}
    rows = sorted(((k, v[1]) for k, v in models.items() if v and v[1] > 0), key=lambda r: -r[1])
    total = sum(v for _, v in rows)
    if not total:
        return y
    fl, fs = font("Bold", 20), font("SemiBold", 20)
    d.text((MARGIN, y), "THEO MÔ HÌNH · 7 NGÀY", font=fl, fill=MID)
    x, x1, bh = MARGIN + d.textlength("THEO MÔ HÌNH · 7 NGÀY", font=fl) + 18, W - MARGIN, 30
    shades = [BLACK, 90, 150, 200, 225]
    full = x1 - x
    for i, (k, v) in enumerate(rows):
        w = full * v / total if i < len(rows) - 1 else x1 - x
        if w <= 0:
            continue
        col = shades[min(i, len(shades) - 1)]
        _rect(d, x, y - 2, x + w - 2, y + bh - 2, col)
        lab = f"{k} {round(100 * v / total)}%"
        if d.textlength(lab, font=fs) < w - 12:
            d.text((x + 8, y + bh / 2 - 2), lab, font=fs, fill=WHITE if col < 160 else BLACK, anchor="lm")
        elif d.textlength(k[:1], font=fs) < w - 6:
            d.text((x + 4, y + bh / 2 - 2), k[:1], font=fs, fill=WHITE if col < 160 else BLACK, anchor="lm")
        x += w
    return y + bh + 10


def _draw_recent3(d, y, limit, now, results=True):
    """Tiêu đề 3 phiên Claude Code gần nhất: tên (đậm) · thời gian + dự án · (1 dòng kết quả nếu đủ chỗ)."""
    items = ((CLAUDE_TASKS or {}).get("items") or [])[:3]
    right = ""
    try:
        ft = _iso((CLAUDE_TASKS or {})["fetched_at"])
        right = f"SỐ LIỆU CŨ · {ft:%H:%M %d/%m}" if (now - ft).total_seconds() > 7200 else ""
    except (KeyError, TypeError):
        pass
    y = _label(d, y, "3 phiên Claude Code gần nhất", right)
    if not items:
        f = font("Regular", 24)
        aw, _ = d.mascot("astronaut", MARGIN, y, 96)
        d.text((MARGIN + aw + 20, y + 30), "Chưa có phiên nào được gửi lên từ Mac.", font=f, fill=MID)
        return y + 110
    ft_t, fm, fr = font("SemiBold", 27), font("Medium", 20), font("Regular", 22)
    tx, tw = MARGIN + 52, W - 2 * MARGIN - 52
    # chọn kiểu đủ chỗ cho cả 3 phiên: đầy đủ (kèm kết quả) → tên + dòng phụ → gọn 1 dòng
    n = len(items)
    per = 37 + 27 + 30 + 14
    if not results or y + per * n > limit:
        results, per = False, 37 + 27 + 14
    if y + per * n > limit:
        fc = font("SemiBold", 25)
        for i, it in enumerate(items):
            d.ellipse([MARGIN, y + 2, MARGIN + 32, y + 34], fill=BLACK if i == 0 else WHITE, outline=BLACK, width=3)
            d.text((MARGIN + 16, y + 18), str(i + 1), font=font("Bold", 18), fill=WHITE if i == 0 else BLACK, anchor="mm")
            meta = _ago(it.get("at"), now) or ""
            mw = d.textlength(meta, font=fm)
            d.text((W - MARGIN - mw, y + 6), meta, font=fm, fill=MID)
            d.text((tx - 4, y + 2), fit(d, it.get("title") or "(không tên)", fc, tw - mw - 16), font=fc, fill=BLACK)
            y += 40
        return y
    for i, it in enumerate(items):
        if y + per - 14 > limit:
            break
        # số thứ tự trong ô tròn
        d.ellipse([MARGIN, y + 2, MARGIN + 36, y + 38], fill=BLACK if i == 0 else WHITE, outline=BLACK, width=3)
        d.text((MARGIN + 18, y + 20), str(i + 1), font=font("Bold", 20), fill=WHITE if i == 0 else BLACK, anchor="mm")
        d.text((tx, y), fit(d, it.get("title") or "(không tên)", ft_t, tw), font=ft_t, fill=BLACK)
        meta = " · ".join(x for x in (_ago(it.get("at"), now), it.get("project") or "") if x)
        d.text((tx, y + 37), fit(d, meta, fm, tw), font=fm, fill=MID)
        if results and it.get("result"):
            d.text((tx, y + 64), fit(d, it["result"], fr, tw), font=fr, fill=DARK)
        y += per
    return y


def _usage_numbers(now):
    u = CLAUDE_USAGE or {}
    f, w = u.get("five_hour") or {}, u.get("seven_day") or {}
    return f.get("utilization"), _iso(f.get("resets_at")), w.get("utilization"), _iso(w.get("resets_at"))


def _rate5(now):
    """Tốc độ phiên 5 giờ (%/giờ), dự kiến cuối phiên (%), giờ chạm 100% (hoặc None)."""
    f, _, _, _ = _usage_numbers(now)
    win = _window(now)
    if not win or f is None:
        return None, None, None
    el = (now - win[0]).total_seconds() / 3600
    if el < 0.1:
        return None, None, None
    rate = f / el
    proj = f + rate * (win[1] - now).total_seconds() / 3600
    hit = now + timedelta(hours=(100 - f) / rate) if rate > 0 and f < 100 and proj >= 100 else None
    return rate, proj, hit


def _rate_week(now):
    _, _, w, wr = _usage_numbers(now)
    if w is None or not wr:
        return None, None
    el = (now - (wr - timedelta(days=7))).total_seconds() / 86400
    if el < 0.05:
        return None, None
    rate = w / el
    return rate, w + rate * (wr - now).total_seconds() / 86400


def _legend(d, y):
    """Chú thích biểu đồ đường, canh phải trên dòng nhãn: mẫu nét vẽ thật + chữ."""
    fz = font("Regular", 20)
    items = [("thực tế", "solid"), ("dự báo", "dash"), ("nhịp đều", "pace")]
    if CLAUDE_STATS:
        items.append(("token/giờ", "bar"))
    x = W - MARGIN
    for txt, kind in reversed(items):
        x -= d.textlength(txt, font=fz)
        d.text((x, y), txt, font=fz, fill=MID)
        x -= 44
        ly = y + 12
        if kind == "bar":
            _rect(d, x + 8, ly - 10, x + 28, ly + 8, 212)
        elif kind == "solid":
            d.line([(x, ly), (x + 36, ly)], fill=BLACK, width=6)
        elif kind == "dash":
            _dashed(d, (x, ly), (x + 36, ly), fill=BLACK, width=4, dash=10, gap=6)
        else:
            _dashed(d, (x, ly), (x + 36, ly), fill=LIGHT, width=3, dash=10, gap=6)
        x -= 22


def _fmt_tok(n, short=False) -> str:
    """Số token gọn kiểu Việt: 1,2 tr · 850 k · 940."""
    if n is None:
        return "--"
    if n >= 1e6:
        v = f"{n / 1e6:.1f}".replace(".", ",").replace(",0", "")
        return v + ("tr" if short else " tr")
    if n >= 1e3:
        return f"{round(n / 1e3)}" + ("k" if short else " k")
    return str(int(n))


def _stats_fresh(now):
    """Thống kê token còn dùng được không (gửi từ Mac trong vòng 2 giờ)."""
    st = CLAUDE_STATS or {}
    t = _iso(st.get("at"))
    return bool(t and (now - t).total_seconds() <= 7200)


def _stats_day(now, dd):
    for row in (CLAUDE_STATS or {}).get("days") or []:
        if row[0] == dd.isoformat():
            return row   # [ngày, token, output, số phiên, số tin nhắn]
    return None


def _stats_hours(now):
    """→ [(giờ bắt đầu, token)] 24 giờ gần nhất, theo giờ địa phương."""
    out = []
    for k, tok, _ in (CLAUDE_STATS or {}).get("hours") or []:
        try:
            out.append((datetime.fromisoformat(k + ":00").replace(tzinfo=TZ), tok))
        except ValueError:
            pass
    return out


def _active(now):
    """Claude Code trên Mac có vừa hoạt động (trong 15 phút) không."""
    t = _iso((CLAUDE_STATS or {}).get("last"))
    return bool(t and (now - t).total_seconds() <= 3600)


def _chart_note(d, x0, y0, x1, y1, text):
    d.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font("Medium", 22), fill=MID, anchor="mm")


# ---------------------------------------------------------------- 3 màn hình
def _screen_overview(d, y, now, bottom):
    """Màn 1 – đầu phiên: 2 vòng đo (5 giờ | tuần) + hàng số + 3 phiên gần nhất."""
    f, fr, w, wr = _usage_numbers(now)
    ft, stale = _claude_fetched(CLAUDE_USAGE, now) if CLAUDE_USAGE else (None, False)
    y = _label(d, y, "Mức sử dụng", (f"SỐ LIỆU CŨ · {ft:%H:%M %d/%m}" if stale else f"số liệu lúc {ft:%H:%M}") if ft else "")
    r = 90
    cy = y + r + 18
    win = _window(now)
    s5 = [f"đặt lại {_when(fr, now)}", f"còn {_fmt_dur(fr - now)}"] if win else ["chưa bắt đầu phiên"]
    sw = [f"đặt lại {_when(wr, now)}", f"còn {_fmt_dur(wr - now)}"] if wr and wr > now else [""]
    _donut(d, W * 0.27, cy, r, f if win else 0, "Phiên 5 giờ", s5)
    _donut(d, W * 0.73, cy, r, w, "Tuần này", sw)
    y = cy + r + 34 + 30 * 2 + 4
    rate, proj, hit = _rate5(now)
    wrate, wproj = _rate_week(now)
    fb = _find_fable(CLAUDE_USAGE or {}) or {}
    done = _tasks_by_day(now, 1)[-1][1]
    stats = [
        (f"{rate:.0f}%" if rate is not None else "--", "mỗi giờ (đều: 20%)"),
        (f"{min(proj, 999):.0f}%" if proj is not None else "--", "dự kiến cuối phiên"),
        ((_fmt_tok((_stats_day(now, now.date()) or [0, 0])[1]), "token hôm nay") if _stats_fresh(now) else
         (f"{wrate:.0f}%" if wrate is not None else "--", "mỗi ngày (đều: 14%)")),
        (f"{round(fb['utilization'])}%" if fb.get("utilization") is not None else str(done or 0),
         "Fable tuần này" if fb.get("utilization") is not None else "phiên hôm nay"),
    ]
    y = _stat_row(d, y, stats) + 6
    y = _gemini_block(d, y, now, bottom - 3 * 40 - 50)
    return _draw_recent3(d, y, bottom, now, results=True)


def _screen_pace(d, y, now, bottom):
    """Màn 2 – giữa phiên: biểu đồ đường phiên 5 giờ + nhịp tuần, có đường nhịp đều và dự báo."""
    f, fr, w, wr = _usage_numbers(now)
    pts = _points(now)
    win = _window(now)
    ft, stale = _claude_fetched(CLAUDE_USAGE, now) if CLAUDE_USAGE else (None, False)
    # --- phiên 5 giờ
    y0 = y
    y = _label(d, y, "Nhịp phiên 5 giờ")
    _legend(d, y0)
    cx0, cx1 = MARGIN + 34, W - MARGIN - 6
    cy0, cy1 = y + 12, y + 178
    rate, proj, hit = _rate5(now)
    if win:
        key = _win_key(win[1])
        ser = [(win[0], 0)] + [(t, v) for t, v, rr, _, _ in pts if _win_key(rr) == key]
        if ft and f is not None and (not ser or ser[-1][0] < ft):
            ser.append((ft, f))
        labs = [(win[0] + timedelta(hours=h), f"{(win[0] + timedelta(hours=h)):%H:%M}") for h in range(6)]
        tb = [(t, t + timedelta(hours=1), v) for t, v in _stats_hours(now)] if _stats_fresh(now) else None
        y = _line_chart(d, cx0, cy0, cx1, cy1, ser, win[0], win[1], now, labs, proj=proj, bars=tb)
    else:
        _line_chart(d, cx0, cy0, cx1, cy1, [], now - timedelta(hours=5), now, now, [], pace=False)
        _chart_note(d, cx0, cy0, cx1, cy1, "Chưa có phiên 5 giờ đang chạy")
        y = cy1 + 34
    stats = [
        (f"{round(f)}%" if f is not None and win else "--", "đang dùng"),
        (f"{rate:.0f}%" if rate is not None else "--", "mỗi giờ (đều: 20%)"),
        (f"{min(proj, 999):.0f}%" if proj is not None else "--", "dự kiến cuối phiên"),
        (f"{hit:%H:%M}" if hit else ("không" if proj is not None else "--"), "chạm 100% lúc"),
    ]
    y = _stat_row(d, y + 2, stats) + 6
    # --- tuần
    y = _label(d, y, "Nhịp tuần · 7 ngày", f"đặt lại {_when(wr, now)}" if wr else "")
    cy0, cy1 = y + 12, y + 128
    wrate, wproj = _rate_week(now)
    if wr:
        w0 = wr - timedelta(days=7)
        key = round(wr.timestamp() / 3600)
        ser = [(w0, 0)] + [(t, v) for t, _, _, v, rr in pts if rr and round(rr.timestamp() / 3600) == key]
        if ft and w is not None and (not ser or ser[-1][0] < ft):
            ser.append((ft, w))
        labs = [(w0 + timedelta(days=i), THU_NGAN[(w0 + timedelta(days=i)).weekday()]) for i in range(0, 8)]
        y = _line_chart(d, cx0, cy0, cx1, cy1, ser, w0, wr, now, labs, proj=wproj)
    else:
        _line_chart(d, cx0, cy0, cx1, cy1, [], now - timedelta(days=7), now, now, [], pace=False)
        _chart_note(d, cx0, cy0, cx1, cy1, "Chưa có số liệu tuần")
        y = cy1 + 34
    left = (wr - now) if wr and wr > now else None
    room = (100 - w) / (left.total_seconds() / 86400) if left and w is not None and left.total_seconds() > 3600 else None
    stats = [
        (f"{round(w)}%" if w is not None else "--", "đã dùng tuần này"),
        (f"{wrate:.0f}%" if wrate is not None else "--", "mỗi ngày (đều: 14%)"),
        (f"{min(wproj, 999):.0f}%" if wproj is not None else "--", "dự kiến lúc đặt lại"),
        (f"{room:.0f}%" if room is not None else "--", "dùng được / ngày"),
    ]
    y = _stat_row(d, y + 2, stats) + 6
    y = _gemini_block(d, y, now, bottom) + 6
    return _draw_recent3(d, y, bottom, now, results=False)


def _screen_stats(d, y, now, bottom):
    """Màn 3 – cuối phiên: cột các phiên 5 giờ gần nhất, % tuần theo ngày, số phiên Claude Code theo ngày."""
    f, fr, w, wr = _usage_numbers(now)
    sess = _sessions(now)
    win = _window(now)
    if win and f is not None:   # phiên hiện tại theo số liệu mới nhất
        key = _win_key(win[1])
        if sess and _win_key(sess[-1]["end"]) == key:
            sess[-1]["peak"] = max(sess[-1]["peak"], f)
        else:
            sess.append({"start": win[0], "end": win[1], "peak": f, "n": 1})
    sess = sess[-6:]
    y = _label(d, y, "Các phiên 5 giờ gần nhất · mức cao nhất", f"{len(sess)} phiên" if sess else "")
    cx0, cx1 = MARGIN + 4, W - MARGIN - 4
    cy0, cy1 = y + 8, y + 160
    if sess:
        bars = []
        for s in sess:
            day = "hôm nay" if s["start"].date() == now.date() else THU_NGAN[s["start"].weekday()]
            bars.append((f"{s['start']:%H:%M}–{s['end']:%H:%M}\n{day}", s["peak"]))
        cur = len(sess) - 1 if win else None
        y = _bar_chart(d, cx0, cy0, cx1, cy1, bars, fmt=lambda v: f"{round(v)}%", vmax=100, hi=cur)
    else:
        d.line([(cx0, cy1), (cx1, cy1)], fill=BLACK, width=3)
        _chart_note(d, cx0, cy0, cx1, cy1, "Đang gom số liệu — cột đầy dần qua từng phiên")
        y = cy1 + 30
    peaks = [s["peak"] for s in sess]
    y += 6
    # 2 biểu đồ cột cạnh nhau: % tuần mỗi ngày | số phiên Claude Code mỗi ngày
    gap = 50
    half = (W - 2 * MARGIN - gap) / 2
    wk = _week_by_day(now)
    st_ok = _stats_fresh(now)
    if st_ok:   # token thật từ Mac
        tk = [(dd, (_stats_day(now, dd) or [0, 0])[1]) for dd, _ in wk]
        tk_fmt, tk_title = (lambda v: _fmt_tok(v, True) if v else ""), "TOKEN MỖI NGÀY"
    else:
        tk = _tasks_by_day(now)
        tk_fmt, tk_title = (lambda v: str(v) if v else ""), "PHIÊN CLAUDE CODE MỖI NGÀY"
    lx0, rx0 = MARGIN, MARGIN + half + gap
    fl = font("Bold", 20)
    d.text((lx0, y), "% TUẦN DÙNG MỖI NGÀY", font=fl, fill=MID)
    d.text((rx0, y), tk_title, font=fl, fill=MID)
    d.line([(MARGIN, y + 34), (W - MARGIN, y + 34)], fill=PALE, width=2)
    by0, by1 = y + 46, y + 160
    lab = lambda dd: "nay" if dd == now.date() else THU_NGAN[dd.weekday()]
    y1 = _bar_chart(d, lx0, by0, lx0 + half, by1, [(lab(dd), v) for dd, v in wk], fmt=lambda v: f"{v:.0f}" if v else "",
                    hi=len(wk) - 1)
    _bar_chart(d, rx0, by0, rx0 + half, by1, [(lab(dd), v) for dd, v in tk], fmt=tk_fmt, hi=len(tk) - 1)
    y = y1 + 4
    used7 = sum(v for _, v in wk)
    days_on = sum(1 for _, v in wk if v > 0)
    stats = [
        (f"{max(peaks):.0f}%" if peaks else "--", "phiên 5 giờ cao nhất"),
        (f"{sum(peaks) / len(peaks):.0f}%" if peaks else "--", "trung bình / phiên"),
        (f"{used7 / days_on:.0f}%" if days_on else "--", "tuần / ngày có dùng"),
        (_fmt_tok(sum(v for _, v in tk)) if st_ok else str(sum(v for _, v in tk)),
         "token 7 ngày" if st_ok else "phiên trong 7 ngày"),
    ]
    y = _stat_row(d, y, stats) + 6
    if st_ok:
        y = _model_mix(d, y, now) + 6
    y = _gemini_block(d, y, now, bottom) + 6
    return _draw_recent3(d, y, bottom, now, results=False)


def render_claude_screen(now: datetime) -> Image.Image:
    today = now.date()
    img = Image.new("L", (PW, PH), WHITE)
    d = ScaledDraw(img)
    phase = int(os.environ.get("DASH_PHASE")) if os.environ.get("DASH_PHASE") else screen_phase(now)

    # ---- đầu trang: PsyDuckky + ngày + lời thoại, rồi dải 3 chặng của phiên 5 giờ
    y = _draw_hero(d, now)
    y = _phase_strip(d, y - 4, now, phase)

    footer_y = H - 46
    if phase == 0:   # danh ngôn chỉ ở màn đầu phiên, 2 màn sau dành chỗ cho biểu đồ
        bottom = _draw_quote(d, footer_y - 18, today) - 24
        _screen_overview(d, y, now, bottom)
    elif phase == 1:
        _screen_pace(d, y, now, footer_y - 18)
    else:
        _screen_stats(d, y, now, footer_y - 18)

    d.line([(MARGIN, footer_y), (W - MARGIN, footer_y)], fill=LIGHT, width=2)
    fz = font("Regular", 22)
    ft, _ = _claude_fetched(CLAUDE_USAGE, now) if CLAUDE_USAGE else (None, False)
    foot = f"Vẽ lúc {now:%H:%M %d/%m}"
    if ft:
        age = int((now - ft).total_seconds() // 60)
        foot += f" · mức dùng đo {ft:%H:%M}" + (f" ({age} phút trước)" if 0 <= age < 600 else "")
    d.text((MARGIN, footer_y + 10), foot, font=fz, fill=MID)
    nxt = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=2 if now.minute >= 50 else 1)).replace(minute=5)
    tag = f"làm mới mỗi giờ · lần tới {nxt:%H:%M}"
    d.text((W - MARGIN - d.textlength(tag, font=fz), footer_y + 10), tag, font=fz, fill=MID)
    return img


def render(events: list[Event], tasks: list[Task], now: datetime, weather: Weather | None = None) -> Image.Image:
    if LAYOUT == "claude":
        return render_claude_screen(now)
    from lunar import solar_to_lunar, year_name

    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    img = Image.new("L", (PW, PH), WHITE)
    d = ScaledDraw(img)
    f_sub = font("Regular", 28)

    if LAYOUT not in ("lich", "claude"):
        # ============ BỐ CỤC ĐẦY ĐỦ: đầu trang gọn (ngày + thời tiết + AQI) → Claude to → việc → lịch
        y = draw_header_compact(d, 36, today, weather)
        y = draw_claude_full(d, y, CLAUDE_USAGE, now)
        d.line([(MARGIN, y - 14), (W - MARGIN, y - 14)], fill=PALE, width=2)
        y += 10
    elif LAYOUT == "claude":
        # ============ BỐ CỤC CLAUDE: không có đầu trang, Claude to ở trên cùng
        y = draw_claude_big(d, 40, CLAUDE_USAGE, now)
        d.line([(MARGIN, y - 20), (W - MARGIN, y - 20)], fill=PALE, width=2)
        y += 14
    else:
        # ============ HEADER: ngày + âm lịch | thời tiết
        y = 56
        d.text((MARGIN, y), THU[today.weekday()], font=font("Bold", 88), fill=BLACK)
        d.text((MARGIN, y + 112), f"{today.day} tháng {today.month}, {today.year}", font=font("SemiBold", 38), fill=DARK)
        ld, lm, ly, leap = solar_to_lunar(today.day, today.month, today.year)
        lunar_txt = f"Âm lịch {ld}/{lm}{' nhuận' if leap else ''} · năm {year_name(ly)}"
        d.text((MARGIN, y + 164), lunar_txt, font=f_sub, fill=MID)

        if weather:
            right = W - MARGIN
            ft = font("Bold", 96)
            t = f"{round(weather.temp)}°"
            tw = d.textlength(t, font=ft)
            d.text((right - tw, y - 6), t, font=ft, fill=BLACK)
            draw_icon(d, weather.icon, int(right - tw - 85), y + 52, 62)
            l1 = f"{weather.desc} · {round(weather.tmin)}–{round(weather.tmax)}°"
            l2 = f"Mưa {weather.rain}%" + (f" · AQI {weather.aqi} {aqi_label(weather.aqi)}" if weather.aqi is not None else "")
            fw = font("Medium", 28)
            d.text((right - d.textlength(l1, font=fw), y + 124), l1, font=fw, fill=DARK)
            d.text((right - d.textlength(l2, font=f_sub), y + 164), l2, font=f_sub, fill=MID)
        y += 222
        d.line([(MARGIN, y), (W - MARGIN, y)], fill=BLACK, width=6)
        y += 32

        # ============ MỨC DÙNG CLAUDE (nếu Mac mini có gửi số liệu)
        if CLAUDE_USAGE:
            y = draw_claude(d, y, CLAUDE_USAGE, now)
            d.line([(MARGIN, y), (W - MARGIN, y)], fill=PALE, width=2)
            y += 28

    ev_today = sorted([e for e in events if event_day(e) == today], key=lambda e: (not e.all_day, e.start or now))
    ev_tom = sorted([e for e in events if event_day(e) == tomorrow], key=lambda e: (not e.all_day, e.start or now))
    timed = [e for e in ev_today if not e.all_day]
    nxt = next((e for e in timed if e.end > now), None)

    # ============ THẺ "TIẾP THEO" (nền đen, nổi bật trên e-ink)
    if nxt and LAYOUT in ("lich", "claude"):
        live = nxt.start <= now
        has_loc = bool(nxt.location)
        ch = 150 if has_loc else 118
        d.rounded_rectangle([MARGIN, y, W - MARGIN, y + ch], radius=18, fill=BLACK)
        label = ("ĐANG DIỄN RA" if live else "TIẾP THEO") + f" · {hm(nxt.start)}–{hm(nxt.end)}"
        d.text((MARGIN + 32, y + 18), label, font=font("SemiBold", 26), fill=PALE)
        d.text((MARGIN + 32, y + 52), fit(d, nxt.title, font("Bold", 44), W - 2 * MARGIN - 64),
               font=font("Bold", 44), fill=WHITE)
        if has_loc:
            d.text((MARGIN + 32, y + 106), fit(d, "@ " + nxt.location, f_sub, W - 2 * MARGIN - 64), font=f_sub, fill=PALE)
        y += ch + 34

    # ---- tính trước khối dưới cùng (lịch hôm nay + ngày mai) để todo lấp phần giữa
    footer_y = H - 64
    compact = LAYOUT not in ("lich", "claude")   # bố cục đầy đủ: hàng việc thấp hơn để hiện được nhiều việc
    task_h = 52 if compact else 66
    min_todo = 62 + (4 if compact else 3) * (task_h + 6) if tasks else 140   # luôn chừa chỗ cho ít nhất 3–4 việc
    cal_max, tom_max = 6, 3

    def _bottom_h(cm, tm):
        cr = min(len(ev_today), cm) or 1
        tr = min(len(ev_tom), tm) or 1
        return (62 + 46 * cr + (36 if len(ev_today) > cm else 0) + 26) + (62 + 44 * tr) + 16

    # thiếu chỗ cho todo → bớt dòng lịch (ngày mai trước, rồi hôm nay)
    while footer_y - _bottom_h(cal_max, tom_max) - y < min_todo and (tom_max > 1 or cal_max > 1):
        if tom_max > 1:
            tom_max -= 1
        else:
            cal_max -= 1
    bottom_y = footer_y - _bottom_h(cal_max, tom_max)

    # ============ VIỆC CẦN LÀM (khu vực chính)
    tasks_open = sorted(tasks, key=lambda t: (t.due is None, t.due or date.max, t.title.lower()))
    overdue = sum(1 for t in tasks_open if t.due and t.due < today)
    due_today = sum(1 for t in tasks_open if t.due == today)
    right = f"{len(tasks_open)} việc" + (f" · {overdue} quá hạn" if overdue else "") + \
        (f" · {due_today} hôm nay" if due_today else "")
    y = section_title(d, y, "Việc cần làm", right if tasks_open else "")
    f_task, box = font("Medium", 32), 36   # mỗi việc đúng 1 dòng, dài thì cắt "…"
    if not tasks_open:
        d.text((MARGIN, y + 6), "Không còn việc nào. Tuyệt vời!", font=font("Regular", 36), fill=MID)
        y += 70
    for i, t in enumerate(tasks_open):
        tag = due_tag(t, today)
        f_tag = font("SemiBold", 22)
        tag_w = int(d.textlength(tag, font=f_tag)) + 28 if tag else 0
        text_w = W - 2 * MARGIN - box - 24 - (tag_w + 20 if tag else 0)
        line = fit(d, t.title, f_task, text_w)
        limit = bottom_y - (16 if i == len(tasks_open) - 1 else 44)  # chừa chỗ cho "+ N việc nữa"
        row_h = task_h
        if y + row_h > limit:
            d.text((MARGIN, y + 4), f"+ {len(tasks_open) - i} việc nữa", font=f_sub, fill=MID)
            y += 44
            break
        d.rounded_rectangle([MARGIN, y + 4, MARGIN + box, y + 4 + box], radius=8, outline=BLACK, width=4)
        d.text((MARGIN + box + 24, y + 22), line, font=f_task, fill=BLACK, anchor="lm")
        if tag:
            x1, x0 = W - MARGIN, W - MARGIN - tag_w
            if tag in ("Quá hạn", "Hôm nay"):
                d.rounded_rectangle([x0, y + 4, x1, y + 40], radius=18, fill=BLACK)
                d.text(((x0 + x1) / 2, y + 22), tag, font=f_tag, fill=WHITE, anchor="mm")
            else:
                d.rounded_rectangle([x0, y + 4, x1, y + 40], radius=18, outline=MID, width=2)
                d.text(((x0 + x1) / 2, y + 22), tag, font=f_tag, fill=DARK, anchor="mm")
        y += row_h
        d.line([(MARGIN + box + 28, y - 8), (W - MARGIN, y - 8)], fill=PALE, width=2)
        y += 6

    # ============ LỊCH HÔM NAY (gọn, ghim phía dưới)
    y = bottom_y
    y = section_title(d, y, "Lịch hôm nay", f"{len(ev_today)} sự kiện" if ev_today else "")
    time_w = 250
    f_ev, f_evb = font("Regular", 32), font("SemiBold", 32)
    if not ev_today:
        d.text((MARGIN, y), "Không có sự kiện nào.", font=f_ev, fill=MID)
        y += 46
    shown = list(ev_today)
    while len(shown) > cal_max:   # thiếu chỗ: bỏ sự kiện đã qua trước, rồi tới cuối danh sách
        past_i = next((k for k, x in enumerate(shown) if not x.all_day and x.end <= now), None)
        shown.pop(past_i if past_i is not None else -1)
    for i, e in enumerate(shown):
        past = (not e.all_day) and e.end <= now
        is_next = e is nxt
        col = LIGHT if past else BLACK
        tf = f_evb if is_next else f_ev
        when = "Cả ngày" if e.all_day else f"{hm(e.start)}–{hm(e.end)}"
        d.text((MARGIN, y), when, font=font("Medium", 28), fill=LIGHT if past else DARK)
        d.text((MARGIN + time_w, y - 2), fit(d, e.title, tf, W - 2 * MARGIN - time_w), font=tf, fill=col)
        if past:  # gạch ngang sự kiện đã qua
            tw = min(d.textlength(fit(d, e.title, tf, W - 2 * MARGIN - time_w), font=tf), W - 2 * MARGIN - time_w)
            d.line([(MARGIN + time_w, y + 20), (MARGIN + time_w + tw, y + 20)], fill=LIGHT, width=2)
        y += 46
    if len(ev_today) > len(shown):
        d.text((MARGIN, y), f"+ {len(ev_today) - len(shown)} sự kiện khác", font=f_sub, fill=MID)
        y += 36
    y += 26

    # ============ NGÀY MAI
    y = section_title(d, y, "Ngày mai · " + THU[tomorrow.weekday()],
                      f"{len(ev_tom)} sự kiện" if len(ev_tom) > tom_max else "")
    if not ev_tom:
        d.text((MARGIN, y), "Chưa có lịch.", font=f_ev, fill=MID)
    for e in ev_tom[:tom_max]:
        d.text((MARGIN, y), "Cả ngày" if e.all_day else hm(e.start), font=font("Medium", 28), fill=DARK)
        d.text((MARGIN + time_w, y - 2), fit(d, e.title, f_ev, W - 2 * MARGIN - time_w), font=f_ev, fill=DARK)
        y += 44

    # ============ FOOTER
    d.line([(MARGIN, footer_y), (W - MARGIN, footer_y)], fill=LIGHT, width=2)
    d.text((MARGIN, footer_y + 16), (f"{THU[today.weekday()]} {today.day}/{today.month} · " if LAYOUT == "claude" else "") + f"Cập nhật {now.strftime('%H:%M %d/%m')}" + _claude_foot(now), font=font("Regular", 24), fill=MID)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site/dashboard.png")
    ap.add_argument("--sample", help="file JSON dữ liệu mẫu (không gọi Google)")
    ap.add_argument("--layout", help="daydu | lich | claude (mặc định lấy từ DASH_LAYOUT)")
    ap.add_argument("--now", help="giả lập thời điểm, vd 2026-11-03T10:30")
    ap.add_argument("--hist", help="file lịch sử mức dùng (mặc định lấy từ DASH_HIST); dữ liệu mẫu thì chỉ đọc")
    args = ap.parse_args()

    global LAYOUT
    if args.layout:
        LAYOUT = args.layout.strip().lower()
    now = datetime.fromisoformat(args.now).replace(tzinfo=TZ) if args.now else datetime.now(TZ)
    if args.sample:
        events, tasks = load_sample(args.sample, now.date())
        sample = json.loads(Path(args.sample).read_text(encoding="utf-8"))
        w = sample.get("weather")
        weather = Weather(**w) if w else None
        global CLAUDE_USAGE, CLAUDE_TASKS, CLAUDE_STATS, GEMINI
        CLAUDE_USAGE = sample.get("claude")
        CLAUDE_TASKS = sample.get("claude_tasks")
        CLAUDE_STATS = sample.get("claude_stats")
        GEMINI = sample.get("gemini")
    else:
        if os.environ.get("DATA_URL"):
            events, tasks = fetch_appscript(os.environ["DATA_URL"], now.date())
        else:
            events, tasks = fetch_google(now.date())
        weather = fetch_weather()
    hist_path = args.hist or os.environ.get("DASH_HIST")
    hist_load(hist_path)
    if not args.sample:
        hist_update(now)
        hist_save(hist_path)
        print("Lịch sử:", len(HIST["u"]), "lần đo,", len(HIST["k"]), "phiên")
    img = render(events, tasks, now, weather)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    print(f"Đã lưu {out} ({len(events)} sự kiện, {len(tasks)} việc, thời tiết: {'có' if weather else 'không'})")


if __name__ == "__main__":
    main()
