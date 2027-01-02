"""Two-stage Pizza Hut Taiwan coupon crawler (M1 AJAX alive probe -> step_2 HTML detail)."""

from __future__ import annotations

import concurrent.futures
import html
import http.client
import json
import random
import re
import ssl
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from crawler.fetch_menu_images import USER_AGENT, fetch_menu_catalog, pick_image_for_coupon

TAIPEI_TZ = timezone(timedelta(hours=8))

PIZZAHUT_HOST = "www.pizzahut.com.tw"
PROMO_PATH = "/promotions/?mode=cpSch&type=plu"

CORE_FULL_RANGES: list[tuple[int, int]] = [
    (16000, 16999),
    (17000, 17499),
    (26250, 26999),
    (27000, 27999),
    (92000, 92050),
    (93000, 93080),
    (94150, 94320),
]

TRAILING_PREFIXES = (15, 16, 17, 26, 27, 28, 91, 92, 93, 94)

KNOWN_PARTNERS = (
    "官網活動",
    "富邦金控",
    "富邦信用卡",
    "台北富邦",
    "富邦",
    "國泰世華",
    "國泰",
    "中國信託",
    "中信",
    "台新銀行",
    "台新",
    "玉山銀行",
    "玉山",
    "聯邦銀行",
    "聯邦",
    "永豐銀行",
    "永豐",
    "第一銀行",
    "華南銀行",
    "彰化銀行",
    "花旗",
    "中華電信",
    "遠傳",
    "台灣大哥大",
    "台哥大",
    "街口支付",
    "悠遊付",
    "LINE Pay",
    "一卡通",
    "85度C",
    "Sunny",
    "Goodlife",
    "全曜",
    "家樂福",
    "大潤發",
    "全聯",
    "康是美",
    "屈臣氏",
    "統一",
    "7-11",
    "全家",
    "蝦皮",
    "momo",
    "PChome",
    "Uber",
    "foodpanda",
    "佛光會",
    "律師節",
    "醫事放射師",
    "護理師",
    "教師",
    "公教",
    "台積電",
    "鴻海",
    "華碩",
    "友達",
    "聯發科",
    "竹科",
    "工研院",
    "長榮",
    "華航",
    "高鐵",
)

BOILERPLATE_PATTERNS = (
    r"\*?外送服務為限區服務[^。\n]*。?",
    r"實際供應以門市為準[^。\n]*。?",
    r"\(因比蕯餅皮每日新鮮現做[^)]*\)",
    r"（因比蕯餅皮每日新鮮現做[^）]*）",
    r"本活動不得與其他優惠併用[^。\n]*。?",
    r"圖片僅供參考[^。\n]*。?",
)

CONSECUTIVE_BLOCK_LIMIT = 3
CONSECUTIVE_UNPARSEABLE_LIMIT = 10

_thread_local = threading.local()


def _get_conn() -> http.client.HTTPSConnection:
    conn = getattr(_thread_local, "conn", None)
    if conn is None:
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection(PIZZAHUT_HOST, timeout=15, context=ctx)
        _thread_local.conn = conn
    return conn


def _reset_conn() -> None:
    conn = getattr(_thread_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        _thread_local.conn = None


def _pace_wait(req_start: float, delay: float, jitter: float, stop_event: threading.Event) -> None:
    target_wait = max(0.0, delay) + random.uniform(0.0, max(0.0, jitter))
    remaining = target_wait - (time.monotonic() - req_start)
    if remaining > 0 and not stop_event.is_set():
        time.sleep(remaining)


def _http_request(
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes | None = None,
    stop_event: threading.Event | None = None,
) -> tuple[int, bytes]:
    """Send keep-alive HTTPS request without following redirects; retries transient socket resets."""
    for attempt in range(3):
        if stop_event and stop_event.is_set():
            return (0, b"")
        try:
            conn = _get_conn()
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            status = resp.status
            if resp.getheader("connection", "").lower() == "close":
                _reset_conn()
            return (status, raw)
        except Exception:
            _reset_conn()
            if attempt < 2:
                time.sleep(0.4 * (attempt + 1) + random.uniform(0.05, 0.2))
    return (-1, b"")


def _probe_m1(code: str, stop_event: threading.Event, delay: float, jitter: float) -> tuple[int, int | None]:
    """Call M1 get_dgtAll endpoint. Returns (http_status, type_id if alive else None)."""
    req_start = time.monotonic()
    form = urllib.parse.urlencode(
        {"mode": "get_dgtAll", "type_id": "", "dType": "plu", "txtPLU": code}
    ).encode()
    headers = {
        "User-Agent": USER_AGENT,
        "Origin": f"https://{PIZZAHUT_HOST}",
        "Referer": f"https://{PIZZAHUT_HOST}/order/",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
    }

    status, raw = _http_request("POST", "/order/?m=ajax", headers, body=form, stop_event=stop_event)
    type_id: int | None = None
    if status == 200 and raw:
        try:
            payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
            if payload.get("success") and isinstance(payload.get("data"), dict):
                type_id = int(payload["data"].get("type_id") or 1025)
        except Exception:
            type_id = None

    _pace_wait(req_start, delay, jitter, stop_event)
    return (status, type_id)


def _fetch_step2(
    code: str,
    type_id: int,
    stop_event: threading.Event,
    delay: float,
    jitter: float,
) -> tuple[int, str]:
    """Fetch step_2 HTML page for a confirmed alive coupon code."""
    req_start = time.monotonic()
    path = f"/order/?mode=step_2&type_id={type_id}&cno={code}"
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
        "Referer": f"https://{PIZZAHUT_HOST}/order/",
        "Connection": "keep-alive",
    }
    status, raw = _http_request("GET", path, headers, body=None, stop_event=stop_event)
    _pace_wait(req_start, delay, jitter, stop_event)

    if status == 200:
        return (200, raw.decode("utf-8", errors="replace"))
    return (status, "")


def fetch_official_promos() -> dict[str, dict[str, str]]:
    """Fetch official promo 5-digit codes and banner images from the Pizza Hut promotions page."""
    official: dict[str, dict[str, str]] = {}
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "zh-TW,zh;q=0.9",
        "Connection": "close",
    }
    status, raw = _http_request("GET", PROMO_PATH, headers)
    if status != 200:
        raise RuntimeError(f"Official promotions page returned HTTP {status}")
    body = raw.decode("utf-8", errors="ignore")

    block_re = re.compile(
        r'<div[^>]+class="[^"]*\bpdpop-li\b[^"]*"[^>]+data-plu="(\d{5})"[^>]*>([\s\S]*?)</div>\s*</div>',
        re.IGNORECASE,
    )
    plu_re = re.compile(r'data-plu="(\d{5})"[^>]*>([\s\S]{0,600})', re.IGNORECASE)
    img_re = re.compile(
        r'(?:src|data-original|data-src)=["\'](https://image\.pizzahut\.com\.tw/dynamic/content/[^"\']+)["\']',
        re.IGNORECASE,
    )
    alt_re = re.compile(r'\balt=["\']([^"\']*)["\']', re.IGNORECASE)

    matched = block_re.findall(body) or plu_re.findall(body)
    for code, snippet in matched:
        img_m = img_re.search(snippet)
        alt_m = alt_re.search(snippet)
        official[code] = {
            "image": img_m.group(1) if img_m else "",
            "alt": html.unescape(alt_m.group(1)).strip() if alt_m else "",
        }

    for code in re.findall(r"\bcno=(\d{5})\b", body):
        official.setdefault(code, {"image": "", "alt": ""})

    print(f"[official] found {len(official)} official promo codes", flush=True)
    return official


def _clean_text(raw_html: str) -> str:
    txt = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in txt.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _format_readable_desc(text: str) -> str:
    """Replace '或' item separators with enumeration commas and break out A/B/C zones."""
    out = re.sub(r"\s*或+(?!(?:者|許|可|於|由|依|以))\s*", "、", text)
    out = re.sub(r"、{2,}", "、", out)
    out = re.sub(r"(?<!\n)[ \t]*([A-C]區[（(])", r"\n\1", out)
    return re.sub(r"\s*\n+\s*", "\n", out).strip(" \t\n;；，,、")


def _strip_boilerplate(text: str) -> str:
    out = text
    for pat in BOILERPLATE_PATTERNS:
        out = re.sub(pat, "", out)
    out = re.sub(r"\s*\n+\s*", "\n", out).strip(" \t\n;；，,")
    return _format_readable_desc(out)


def _clean_title(code: str, raw_h1: str) -> str:
    t = html.unescape(raw_h1).strip()
    t = re.sub(rf"^{re.escape(code)}[\s\-－—:：]*", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -－—")
    return t or raw_h1


def _detect_partner(title: str, is_official: bool) -> str:
    if is_official:
        return "官網活動"
    for name in KNOWN_PARTNERS:
        if name.lower() in title.lower():
            return name
    prefix_m = re.match(r"^([A-Za-z0-9\u4e00-\u9fff]{2,6}?)(?:專屬|獨享|聯名|合作|限定|優惠|會員)", title)
    if prefix_m:
        return prefix_m.group(1)
    return "隱藏合作"


def _classify_size(combined: str, price: int) -> str:
    if any(k in combined for k in ("大比薩", "13吋", "13\"", "買大送大", "買大送小")):
        return "大比薩"
    if any(k in combined for k in ("小比薩", "9吋", "買小送小", "買小送")):
        return "小比薩"
    if any(k in combined for k in ("個人比薩", "6吋", "個人餐", "獨享比薩", "紙包筆管麵", "紙包飯", "筆管麵", "焗烤千層麵", "燉飯", "千層麵")):
        return "個人餐"
    if "比薩" in combined:
        if price <= 185:
            return "個人餐"
        if price >= 450:
            return "大比薩"
        return "小比薩"
    return "副食點心"


def _detect_delivery(combined: str) -> str:
    if "APP會員限定" in combined or "APP專屬" in combined or "限PK APP" in combined:
        return "APP限定"
    has_takeout = "外帶" in combined
    has_delivery = "外送" in combined
    if has_takeout and has_delivery:
        return "外帶/外送"
    if has_delivery:
        return "外送"
    if has_takeout:
        return "限外帶"
    return "外帶/外送"


def _extract_tags(combined: str, items_summary: str = "") -> list[str]:
    clean = (
        combined
        .replace("BBQ黃金嫩雞", "")
        .replace("義式培根薯金幣", "")
        .replace("白醬炭烤雞肉筆管麵", "")
        .replace("炭烤雞肉筆管麵", "")
    )
    tags: list[str] = []
    if ("附餐" in items_summary or "拼盤" in items_summary) if items_summary else any(
        k in clean for k in ("薯金幣", "雞軟骨", "雞球", "芝心腸", "腿排", "烤雞", "QQ球", "鱈魚塊", "甜不辣", "杏鮑菇", "副食", "點心", "拼盤", "蛋撻", "起司塔", "海鮮煎餅", "酥炸")
    ):
        tags.append("副食")
    if ("飲料" in items_summary) if items_summary else any(
        k in clean for k in ("可樂", "七喜", "原萃", "茉香柚茶", "飲料", "雪碧", "紅茶", "綠茶", "玉米濃湯")
    ):
        tags.append("飲料")
    if any(k in clean for k in ("烤雞", "腿排", "BBQ烤雞", "醬烤BBQ")):
        tags.append("烤雞")
    if "雞軟骨" in clean:
        tags.append("雞軟骨")
    if "QQ球" in clean:
        tags.append("QQ球")
    if "章魚燒" in combined:
        tags.append("章魚燒")
    if any(k in combined for k in ("蛋奶素", "奶素", "五辛素", "全素", "純素", "蔬食")):
        tags.append("素食")
    if re.search(r"買一送一|買大送大|買小送小|1\+1|買\s*1\s*個[^送]{0,180}(?:比薩|披薩)[^送]{0,120}送\s*1\s*個[^送]{0,40}(?:比薩|披薩)", combined):
        tags.append("買一送一")
    return tags


FLAVOR_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("和風章魚燒", ("和風章魚燒", "丸勝日式章魚燒")),
    ("彩蔬鮮菇", ("彩蔬鮮菇",)),
    ("炙燒明太子嫩雞", ("炙燒明太子嫩雞",)),
    ("超級總匯", ("超級總匯",)),
    ("鐵板雙牛", ("鐵板雙牛",)),
    ("超級夏威夷", ("超級夏威夷",)),
    ("日式照燒雞", ("日式照燒雞",)),
    ("夏威夷", ("夏威夷",)),
    ("韓式泡菜豬五花", ("韓式泡菜豬五花", "泡菜豬五花", "韓式泡菜五花")),
    ("炙燒豬肉總匯", ("炙燒豬肉總匯",)),
    ("四小福", ("四小福",)),
    ("蒜香起司燻雞培根", ("蒜香起司燻雞培根",)),
    ("火辣辣墨西哥", ("火辣辣墨西哥",)),
    ("松露蕈菇起司丁", ("松露蕈菇起司丁", "松露蕈菇起司", "松露起司丁")),
    ("香濃蒜香海鮮", ("香濃蒜香海鮮",)),
    ("法式海陸盛宴", ("法式海陸盛宴",)),
    ("千島海鮮盛宴", ("千島海鮮盛宴",)),
    ("雙層美式臘腸", ("雙層美式臘腸",)),
    ("熱帶鳳梨海鮮總匯", ("熱帶鳳梨海鮮總匯",)),
    ("松露金薯雙起司", ("松露金薯雙起司",)),
    ("醬燒鮮蛤田園", ("醬燒鮮蛤田園",)),
    ("經典海鮮四重奏", ("經典海鮮四重奏",)),
    ("韓風醬烤雪花牛", ("韓風醬烤雪花牛", "韓式醬烤雪花牛")),
    ("松露干貝鮮蝦起司", ("松露干貝鮮蝦起司",)),
    ("BBQ黃金嫩雞", ("BBQ黃金嫩雞",)),
    ("起司燻雞菠菜", ("起司燻雞菠菜", "燻雞菠菜")),
    ("經典費城起司牛肉", ("經典費城起司牛肉", "經典費城起司牛", "費城牛肉起司")),
    ("義式培根黃金薯", ("義式培根黃金薯", "義式培根薯金幣")),
    ("五重起司蒜香雞", ("五重起司蒜香雞",)),
    ("松露海鮮起司", ("松露海鮮起司", "松露海鮮")),
    ("霸王雙雞", ("霸王雙雞",)),
]


def _extract_flavors(combined: str) -> list[str]:
    """Return canonical pizza flavors explicitly listed in a coupon."""
    flavors: list[str] = []
    for canonical, aliases in FLAVOR_RULES:
        haystack = combined
        if canonical == "夏威夷":
            haystack = haystack.replace("超級夏威夷", "")
        elif canonical == "松露海鮮起司":
            haystack = haystack.replace("松露干貝鮮蝦起司", "")
        if any(alias in haystack for alias in aliases):
            flavors.append(canonical)
    return flavors


def _has_open_flavor(text: str) -> bool:
    """Return True when a coupon allows any flavor under a price cap."""
    return bool(re.search(r"限(?:定)?\s*(?:NT)?\$?\s*\d+\s*元?\s*(?:\(含\)|含)?\s*以下|20種以上口味任選", text))


ITEMS_CN_NUM = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
ITEMS_SIDE_KW = (
    "烤雞", "腿排", "雞軟骨", "薯金幣", "QQ球", "鱈魚塊", "芝心腸", "蝦球",
    "雞柳條", "嫩雞球", "雞球", "樂事", "甜不辣", "杏鮑菇", "豬肉條", "海鮮煎餅",
    "煎餅", "起司塔", "副食", "點心", "蛋撻", "巴斯克", "洋蔥圈", "薯條", "起司條",
)
ITEMS_DRINK_KW = (
    "可樂", "七喜", "雪碧", "原萃", "綠茶", "紅茶", "柚茶", "玉米濃湯", "濃湯", "飲品", "飲料",
)
ITEMS_PASTA_KW = ("筆管麵", "起司麵", "彩蔬麵", "義大利麵", "千層麵")
ITEMS_RICE_KW = ("燉飯", "紙包飯")
ITEMS_PLATTER_KW = ("拼盤",)
ITEMS_ORDER = [
    "火山熔岩大披薩", "芝心大披薩", "薄脆大披薩", "鬆厚大披薩", "大披薩",
    "芝心小披薩", "薄脆小披薩", "鬆厚小披薩", "小披薩",
    "個人薄披薩", "個人軟歐披薩", "芝心個人披薩", "鬆厚個人披薩", "個人披薩",
    "鬆厚披薩", "披薩",
    "筆管麵", "義大利麵", "燉飯", "麵或飯",
    "拼盤",
    "附餐", "附餐或飲料", "飲料",
]


def _to_item_qty(token: str) -> int:
    return int(token) if token.isdigit() else ITEMS_CN_NUM.get(token, 1)


def _split_top_level_clauses(text: str) -> list[str]:
    """Split on top-level '+'/'＋' outside brackets so nested flavor lists stay intact."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch in "(（{「":
            depth += 1
            buf.append(ch)
        elif ch in ")）}」":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch in "+＋" and depth == 0:
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _classify_item_clause(clause: str) -> tuple[str | None, int]:
    """Classify a single normalized clause into (canonical_item_label, quantity)."""
    c = clause.strip(" 、，,。;；-－—:")
    if not c:
        return None, 0

    c_head = re.split(r"[:：]", c, maxsplit=1)[0]
    c_head_no_sausage = c_head.replace("芝心腸", "")
    is_pizza = bool(
        re.search(r"比薩|披薩|Flatzz", c_head, re.IGNORECASE)
        or re.search(r"(?:13|10|9|九|6)吋\s*(?:鬆厚|芝心|薄脆|軟歐)", c_head_no_sausage)
        or re.search(r"個人薄(?:比薩|披薩)|Flatzz", c, re.IGNORECASE)
    )

    if is_pizza:
        size = None
        if re.search(r'13吋|13"|大比薩|大披薩|大鬆厚|大芝心', c_head_no_sausage):
            size = "大"
        elif re.search(r"10吋|9吋|九吋|小比薩|小披薩|小鬆厚|小芝心", c_head_no_sausage):
            size = "小"
        elif re.search(r"6吋|個人|獨享|Flatzz", c, re.IGNORECASE):
            size = "個人"
        elif re.search(r"13吋|大比薩|大披薩", c):
            size = "大"
        elif re.search(r"10吋|9吋|九吋|小比薩|小披薩", c):
            size = "小"
        elif re.search(r"6吋|個人|Flatzz", c, re.IGNORECASE):
            size = "個人"

        crust = ""
        if "火山" in c_head_no_sausage or "熔岩" in c_head_no_sausage:
            crust = "火山熔岩"
        elif "芝心" in c_head_no_sausage:
            crust = "芝心"
        elif "Flatzz" in c or "個人薄" in c or "義式薄" in c or "薄脆" in c_head_no_sausage:
            crust = "薄" if size == "個人" else "薄脆"
        elif "軟歐" in c_head_no_sausage:
            crust = "軟歐"
        elif "鬆厚" in c_head_no_sausage:
            crust = "鬆厚"

        if size == "個人" and crust in ("薄", "軟歐"):
            label = f"個人{crust}披薩"
        elif size:
            label = f"{crust}{size}披薩"
        else:
            label = f"{crust}披薩"

        qty = 1
        m_qty = re.search(r"(?:買|送|指定|任選|單點)?\s*([1-9一二兩三四五六七八九])\s*(?:個|份)(?!\s*(?:選|區))", c_head)
        if m_qty:
            qty = _to_item_qty(m_qty.group(1))
        else:
            m_qty2 = re.search(r"(?:比薩|披薩|自由選)[^\d一二兩三四五六七八九]{0,8}([1-9一二兩三四五六七八九])\s*個", c_head)
            if m_qty2:
                qty = _to_item_qty(m_qty2.group(1))

        m_choice = re.search(r"[\(（\{]?(?:口味)?\d*\s*選\s*(\d+)|任選\s*(\d+)\s*個", c_head)
        if m_choice:
            k = int(m_choice.group(1) or m_choice.group(2))
            if k > qty:
                qty = k

        zones_in_head = re.findall(r"[A-D]區?", c_head)
        if len(zones_in_head) >= 2 and re.search(r"各(?:區)?(?:任)?選?\s*1\s*個", c_head) and qty == 1:
            qty = len(zones_in_head)

        return label, qty

    c_no_fp = c.replace("白醬炭烤雞肉筆管麵", "筆管麵").replace("炭烤雞肉筆管麵", "筆管麵")
    has_platter = any(k in c_no_fp for k in ITEMS_PLATTER_KW)
    has_pasta = any(k in c_no_fp for k in ITEMS_PASTA_KW)
    has_rice = any(k in c_no_fp for k in ITEMS_RICE_KW)
    has_side = any(k in c_no_fp for k in ITEMS_SIDE_KW)
    has_drink = any(k in c_no_fp for k in ITEMS_DRINK_KW)

    qty = 1
    m_sel = re.search(r"(?:副食|飲品|飲料|點心|口味)?\s*\d+\s*選\s*(\d+)", c)
    m_any = re.search(r"任選\s*(\d+)\s*(?:個|份|瓶|罐|杯)", c)
    if m_sel:
        qty = int(m_sel.group(1))
    elif m_any:
        qty = int(m_any.group(1))
    else:
        m_unit = re.match(r"^(?:買|送|單點|加購)?\s*([2-9])\s*(?:份|瓶|罐)", c)
        if m_unit and "、" not in c:
            qty = int(m_unit.group(1))

    if has_platter and not (has_side or has_drink or has_pasta or has_rice):
        return "拼盤", qty
    if (has_pasta or has_rice) and not (has_side or has_drink):
        if has_pasta and has_rice:
            return "麵或飯", qty
        if has_pasta:
            return ("筆管麵" if "筆管麵" in c and "起司麵" not in c and "彩蔬麵" not in c else "義大利麵"), qty
        return "燉飯", qty
    if has_side and has_drink:
        return "附餐或飲料", qty
    if has_platter and has_side:
        return "拼盤", qty
    if has_side:
        return "附餐", qty
    if has_drink:
        return "飲料", qty

    return None, 0


def _normalize_item_segment(seg: str) -> list[str]:
    """Strip price/channel wrappers and split top-level item clauses."""
    s = re.sub(r"^(?:小比薩套餐\s*)?(?:套餐說明[:：]\s*)?", "", seg)
    s = re.sub(r"^\(可自費外送費\)\s*", "", s)
    s = re.sub(r"^(?:外帶\s*/\s*外送|外送\s*/\s*外帶|外帶|外送|限時折扣！)\s*[-－—]?\s*", "", s)
    s = re.sub(r"^\(可自費外送費\)\s*", "", s)
    s = re.sub(r"^\(部分商品限量供應售完為止\)\s*", "", s)
    s = re.sub(r"[+＋]\s*(?:NT)?\$?\s*\d+\s*元?\s*(?:即可獲得|即享|加購)", " + ", s)
    s = re.sub(
        r"(?:[=＝]\s*(?:此套餐合計|套餐合計特價|超特價|特價合計|優惠價|特價)?\s*|[-－—]\s*(?:超特價|特價合計|優惠價|特價)\s*|此套餐\$?合計\s*|(?<!\d)特價\s*)(?:NT)?\$?\s*[\d,]+\s*元?起?[！!]?(?:\s*[\(（\{][^\)）\}]*(?:原價|最高價值|最高市值|原值|現省|再省|省\$|省NT)[^\)）\}]*[\)）\}])*",
        " ",
        s,
    )
    s = re.sub(r"[\(（\{][^\)）\}]*(?:原價|最高價值|最高市值|原值|現省|再省|省\$|省NT)[^\)）\}]*[\)）\}]", " ", s)
    s = re.sub(r"[，,\s]*(?:特價)?\s*(?:NT)?\$?\s*[\d,]+\s*元?起[！!]?", " ", s)
    s = re.sub(r"(?:再加碼贈送|再加碼送|加碼贈送|加碼送|再贈送|再送|再享好禮|再享)(?:\s*\d+選\d+\s*)?[:：]?", " + ", s)
    s = re.sub(
        r"(?<!外)(?<!贈)送(?=\s*(?:\d|一|二|兩|三|四|五|六|七|八|九|BBQ|厚燒|黃金|酥炸|嫩雞|薯金幣|麻糬|巧克力|抹茶|烤雞|可樂|七喜|原萃|玉米|大比薩|小比薩|個人|鬆厚|芝心))",
        " + ",
        s,
    )
    return _split_top_level_clauses(s)


def _extract_items_summary(cleaned_desc: str, title: str = "") -> str:
    """Summarize coupon entitlements into concise item*qty tokens."""
    lines = [ln.strip() for ln in cleaned_desc.splitlines() if ln.strip() and not ln.strip().startswith("*")]
    text = " ".join(lines)
    text = re.sub(r"第一個大比薩限定.*$", "", text)

    # Protect zone joins, promo '1+1' labels, and unparenthesized half-and-half flavor combos.
    text = re.sub(r"([A-D]區?)\s*[+＋]\s*(?=[A-D](?:區|\b|[^A-Za-z]))", r"\1&", text)
    text = re.sub(r"(?:小比薩|大比薩|個人比薩)\s*1\s*[+＋]\s*1\s*", "", text)
    text = re.sub(r"(和風章魚燒|松露蕈菇起司丁|超級總匯)\s*[+＋]\s*(鐵板雙牛|日式照燒雞)", r"\1&\2", text)

    zone_splits = list(re.finditer(r"(?<![A-D&+＋\(（])([A-D藍紅黃綠白]區)(?=\s*(?:\d+[個份]|\d+選\d|[\(（:]|[:：]|選\d|飲品|副食))", text))
    real_zones = [
        m for m in zone_splits
        if not text[m.end():m.end() + 12].startswith(("&", "+", "＋", "各"))
    ]

    clauses_text = text
    zone_clauses: list[str] = []
    if real_zones:
        header = text[:real_zones[0].start()].strip()
        z_segs = [
            text[m.start():(real_zones[idx + 1].start() if idx + 1 < len(real_zones) else len(text))].strip()
            for idx, m in enumerate(real_zones)
        ]
        header_has_item = bool(re.search(r"比薩|披薩|筆管麵|燉飯|拼盤|腿排|雞軟骨|烤雞|QQ球|薯金幣|可樂", header))
        stripped_zones = [re.sub(r"^[A-D藍紅黃綠白]區\s*[:：]?\s*", "", z) for z in z_segs]
        zones_have_items = any(
            re.search(r"比薩|披薩|副食|飲品|飲料|筆管麵|燉飯|拼盤", re.split(r"[:：]", z, maxsplit=1)[0])
            for z in stripped_zones
        )
        all_zones_define_items = len(stripped_zones) >= 2 and all(
            re.search(r"^\d+\s*[個份]|^(?:飲品|副食|飲料)", z)
            for z in stripped_zones
        )
        header_bogo = bool(re.search(r"買小送小|買大送大|買大送小", header))
        if header_bogo:
            expanded = (
                header.replace("買大送大", "2個大比薩")
                .replace("買大送小", "1個大比薩+1個小比薩")
                .replace("買小送小", "2個小比薩")
            )
            zone_clauses = stripped_zones
            clauses_text = expanded
        elif (zones_have_items and not header_has_item) or all_zones_define_items:
            zone_clauses = stripped_zones
            clauses_text = ""
        else:
            clauses_text = header

    raw_clauses: list[str] = []
    for zc in zone_clauses:
        raw_clauses.extend(_normalize_item_segment(zc))
    if clauses_text:
        raw_clauses.extend(_normalize_item_segment(clauses_text))

    counts: dict[str, int] = {}
    for cl in raw_clauses:
        label, qty = _classify_item_clause(cl)
        if label:
            counts[label] = counts.get(label, 0) + qty

    parts = [f"{k}*{counts[k]}" for k in ITEMS_ORDER if k in counts]
    parts.extend(f"{k}*{v}" for k, v in counts.items() if k not in ITEMS_ORDER)
    if parts:
        return "、".join(parts)

    if "買大送大" in title:
        return "大披薩*2"
    if "買大送小" in title:
        return "大披薩*1、小披薩*1"
    if "買小送小" in title:
        return "小披薩*2"
    return ""


def _summarize_formula(cleaned_desc: str, title: str) -> str:
    single = cleaned_desc.replace("\n", " ").strip()
    single = re.sub(r"^\(可自費外送費\)", "", single).strip()
    single = re.sub(r"^外帶/外送\s*", "", single)
    single = re.sub(r"^外帶\s*", "", single)
    single = re.sub(r"[=＝]\s*(?:特價合計|優惠價)?\s*(?:NT)?\$?\s*\d[\d,]*\s*元?(?:\([^)]*(?:原價|最高價值)[^)]*\))?.*$", "", single).strip()
    if len(single) >= 6:
        return single if len(single) <= 88 else single[:85].rstrip("、＋+ ") + "…"
    return title


def parse_coupon_html(
    code: str,
    raw_html: str,
    official_info: dict[str, str] | None,
    catalog: dict[str, Any],
    type_id: int = 1025,
) -> dict[str, Any] | None:
    """Parse raw step_2 HTML into a structured coupon record, or return None if invalid."""
    if not raw_html or "資料錯誤" in raw_html[:6000] or "不適用網路訂購" in raw_html:
        return None

    h1_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", raw_html, re.IGNORECASE)
    price_m = re.search(r'<div[^>]+class="[^"]*\bdescPrice\b[^"]*"[^>]*>([\s\S]*?)</div>', raw_html, re.IGNORECASE)
    desc_m = re.search(r'<div[^>]+class="[^"]*\bdescTop\b[^"]*"[^>]*>([\s\S]*?)</div>', raw_html, re.IGNORECASE)
    og_m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', raw_html, re.IGNORECASE)

    raw_h1 = _clean_text(h1_m.group(1)) if h1_m else (official_info.get("alt", "") if official_info else "")
    raw_desc = _clean_text(desc_m.group(1)) if desc_m else ""
    if not raw_h1 and not desc_m:
        return None

    price_digits = re.sub(r"[^\d]", "", _clean_text(price_m.group(1))) if price_m else ""
    if not price_digits:
        fallback_m = re.search(r"(?:NT)?\$\s*([\d,]+)\s*元?\s*起", raw_desc)
        if fallback_m:
            price_digits = fallback_m.group(1).replace(",", "")
    if not price_digits:
        return None
    price = int(price_digits)
    if price <= 0 or price > 20000:
        return None

    cleaned_desc = _strip_boilerplate(raw_desc)
    combined = f"{raw_h1} {raw_desc}"

    msrp: int | None = None
    msrp_m = re.search(r"(?:最高價值|原價|總價值)\s*(?:NT)?\$?\s*([\d,]+)\s*元?", combined)
    if msrp_m:
        msrp_val = int(msrp_m.group(1).replace(",", ""))
        if msrp_val > price:
            msrp = msrp_val

    is_official = official_info is not None
    title = _clean_title(code, raw_h1 or cleaned_desc[:28])
    partner = _detect_partner(raw_h1, is_official)
    size = _classify_size(f"{title} {cleaned_desc}", price)
    delivery = _detect_delivery(combined)
    formula = _summarize_formula(cleaned_desc, title)
    items_summary = _extract_items_summary(cleaned_desc, title)
    tags = _extract_tags(f"{title} {cleaned_desc}", items_summary)
    flavors = _extract_flavors(f"{title} {cleaned_desc}")
    open_flavor = _has_open_flavor(cleaned_desc)

    official_img = official_info.get("image") if official_info else None
    og_img = og_m.group(1) if og_m else None
    image = pick_image_for_coupon(code, title, cleaned_desc, size, official_img, og_img, catalog)

    return {
        "code": code,
        "typeId": type_id,
        "title": title,
        "partner": partner,
        "source": "official" if is_official else "hidden",
        "size": size,
        "delivery": delivery,
        "price": price,
        "msrp": msrp,
        "image": image,
        "formula": formula,
        "itemsSummary": items_summary,
        "description": cleaned_desc or title,
        "tags": tags,
        "flavors": flavors,
        "openFlavor": open_flavor,
    }


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _build_core_targets(mode: str, existing_codes: set[str], official_codes: set[str]) -> list[str]:
    targets: set[int] = set()
    for c in existing_codes | official_codes:
        if c.isdigit() and len(c) == 5:
            targets.add(int(c))

    if mode == "full":
        for start, end in CORE_FULL_RANGES:
            targets.update(range(start, end + 1))
    else:
        by_prefix: dict[int, int] = {}
        for c in existing_codes:
            if c.isdigit() and len(c) == 5:
                pref = int(c[:2])
                by_prefix[pref] = max(by_prefix.get(pref, pref * 1000 - 1), int(c))
        for pref in TRAILING_PREFIXES:
            block_max = pref * 1000 + 999
            if pref in by_prefix:
                tail_start = by_prefix[pref] + 1
                tail_end = min(block_max, tail_start + 49)
                if tail_start <= tail_end:
                    targets.update(range(tail_start, tail_end + 1))
            else:
                targets.update(range(pref * 1000, pref * 1000 + 30))

    return [f"{n:05d}" for n in sorted(targets)]


def _select_out_of_range_probes(scheduled_set: set[str], probe_count: int) -> list[str]:
    """Stratified random sample across untouched 1,000-code blocks in 10000..99999."""
    if probe_count <= 0:
        return []

    buckets: list[list[int]] = []
    for block_start in range(10000, 100000, 1000):
        candidates = [n for n in range(block_start, block_start + 1000) if f"{n:05d}" not in scheduled_set]
        if candidates:
            buckets.append(candidates)

    if not buckets:
        return []

    random.shuffle(buckets)
    picked: list[int] = []
    idx = 0
    while len(picked) < probe_count and buckets:
        bucket = buckets[idx % len(buckets)]
        if bucket:
            picked.append(bucket.pop(random.randrange(len(bucket))))
            idx += 1
        else:
            buckets.pop(idx % len(buckets))
    return [f"{n:05d}" for n in picked]


def _save_checkpoint(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def run_scan(
    project_root: Path,
    mode: str = "full",
    random_probes: int = 150,
    m1_workers: int = 1,
    m1_delay: float = 0.55,
    m1_jitter: float = 0.20,
    m1_break_every: int = 120,
    m1_break_sec: float = 12.0,
    step2_delay: float = 0.90,
    step2_jitter: float = 0.30,
    step2_break_every: int = 80,
    step2_break_sec: float = 15.0,
    max_m1: int = 0,
    resume: bool = True,
    refresh_all: bool = False,
) -> dict[str, Any]:
    """Run two-stage coupon crawl safely at calibrated rate limits with checkpoints."""
    coupons_path = project_root / "site" / "data" / "coupons.json"
    discoveries_path = project_root / "crawler" / "out_of_range_discoveries.json"
    checkpoint_path = project_root / "crawler" / "scan_checkpoint.json"

    existing_doc = _load_json(coupons_path, {})
    existing_coupons = existing_doc.get("coupons", []) if isinstance(existing_doc, dict) else []
    existing_by_code = {c["code"]: c for c in existing_coupons if isinstance(c, dict) and "code" in c}
    discoveries_doc = _load_json(discoveries_path, {"lastCheckedAt": None, "totalRandomProbes": 0, "discoveries": []})
    if not isinstance(discoveries_doc, dict) or not isinstance(discoveries_doc.get("discoveries"), list):
        discoveries_doc = {"lastCheckedAt": None, "totalRandomProbes": 0, "discoveries": []}

    ckpt: dict[str, Any] | None = None
    if resume and checkpoint_path.exists():
        loaded_ckpt = _load_json(checkpoint_path, None)
        if isinstance(loaded_ckpt, dict) and loaded_ckpt.get("mode") == mode:
            ckpt = loaded_ckpt
            print(
                f"[resume] m1_done={len(ckpt.get('m1_checked', []))}/{len(ckpt.get('coreTargets', [])) + len(ckpt.get('sentinelTargets', []))}, "
                f"alive={len(ckpt.get('alive', {}))}, parsed={len(ckpt.get('details', {}))}",
                flush=True,
            )

    if ckpt is None:
        official_map = fetch_official_promos()
        time.sleep(2.5)
        core_targets = _build_core_targets(mode, set(existing_by_code.keys()), set(official_map.keys()))
        sentinel_targets = _select_out_of_range_probes(set(core_targets), random_probes)
        ckpt = {
            "mode": mode,
            "officialMap": official_map,
            "coreTargets": core_targets,
            "sentinelTargets": sentinel_targets,
            "m1_checked": [],
            "alive": {},
            "sentinelHits": [],
            "details": {},
        }
        _save_checkpoint(checkpoint_path, ckpt)

    official_map: dict[str, dict[str, str]] = dict(ckpt.get("officialMap", {}))
    core_targets: list[str] = ckpt["coreTargets"]
    sentinel_targets: list[str] = ckpt["sentinelTargets"]
    sentinel_set = set(sentinel_targets)
    m1_checked: set[str] = set(ckpt["m1_checked"])
    alive_map: dict[str, int] = dict(ckpt["alive"])
    sentinel_hits: list[str] = list(ckpt["sentinelHits"])
    details_map: dict[str, dict[str, Any]] = dict(ckpt["details"])

    # Stage 1: M1 AJAX alive probing
    pending_all = [c for c in (core_targets + sentinel_targets) if c not in m1_checked]
    batch_targets = pending_all[:max_m1] if max_m1 > 0 else pending_all
    total_m1 = len(core_targets) + len(sentinel_targets)
    print(
        f"[stage1-m1] mode={mode} total={total_m1} this_run={len(batch_targets)} "
        f"workers={m1_workers} delay={m1_delay:.2f}+{m1_jitter:.2f}s break={m1_break_every}/{m1_break_sec:.0f}s",
        flush=True,
    )

    stop_event = threading.Event()
    lock = threading.Lock()
    consecutive_blocked = 0
    blocked_total = 0

    def handle_m1_code(code: str, expand_sentinels: bool) -> list[str]:
        nonlocal consecutive_blocked, blocked_total
        status, type_id = _probe_m1(code, stop_event, delay=m1_delay, jitter=m1_jitter)
        hit_sentinels: list[str] = []
        with lock:
            if status in (403, 429) or status >= 500:
                blocked_total += 1
                consecutive_blocked += 1
                if consecutive_blocked >= CONSECUTIVE_BLOCK_LIMIT:
                    stop_event.set()
                return []
            if status <= 0:
                return []
            consecutive_blocked = 0
            m1_checked.add(code)
            if type_id is not None:
                alive_map[code] = type_id
                if expand_sentinels and code in sentinel_set and code not in sentinel_hits:
                    sentinel_hits.append(code)
                    hit_sentinels.append(code)
        return hit_sentinels

    def probe_neighbors(hit_codes: list[str]) -> None:
        neighbors: list[str] = []
        for code_str in hit_codes:
            center = int(code_str)
            for offset in range(-25, 26):
                cand = center + offset
                if 10000 <= cand <= 99999:
                    cand_s = f"{cand:05d}"
                    if cand_s not in m1_checked and cand_s not in neighbors:
                        neighbors.append(cand_s)
        if not neighbors:
            return
        print(f"[sentinel] out-of-range hit {hit_codes} -> probing {len(neighbors)} neighbors", flush=True)
        for nb in neighbors:
            if stop_event.is_set():
                break
            handle_m1_code(nb, expand_sentinels=False)
            if nb in alive_map and nb not in sentinel_hits:
                sentinel_hits.append(nb)

    t_m1 = time.monotonic()
    processed_now = 0

    if m1_workers <= 1:
        for idx, code in enumerate(batch_targets, start=1):
            if stop_event.is_set():
                break
            new_hits = handle_m1_code(code, expand_sentinels=True)
            processed_now = idx
            if new_hits and not stop_event.is_set():
                probe_neighbors(new_hits)

            if idx % 50 == 0 or idx == len(batch_targets) or stop_event.is_set():
                ckpt["m1_checked"] = sorted(m1_checked)
                ckpt["alive"] = alive_map
                ckpt["sentinelHits"] = sentinel_hits
                _save_checkpoint(checkpoint_path, ckpt)
                elapsed = max(0.1, time.monotonic() - t_m1)
                print(
                    f"[stage1-m1] {len(m1_checked)}/{total_m1} checked "
                    f"(batch={idx}/{len(batch_targets)}, alive={len(alive_map)}, {idx / elapsed * 60:.1f} req/min)",
                    flush=True,
                )

            if stop_event.is_set():
                break

            if m1_break_every > 0 and idx % m1_break_every == 0 and idx < len(batch_targets):
                _reset_conn()
                rest = m1_break_sec * random.uniform(0.85, 1.15)
                print(f"[stage1-m1] breather {rest:.1f}s (session reset)", flush=True)
                time.sleep(rest)
    else:
        chunk_size = max(1, m1_break_every)
        for start in range(0, len(batch_targets), chunk_size):
            batch = batch_targets[start : start + chunk_size]
            new_hits_batch: list[str] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=m1_workers) as pool:
                for hits in pool.map(lambda c: handle_m1_code(c, True), batch):
                    new_hits_batch.extend(hits)
            processed_now = min(start + len(batch), len(batch_targets))
            if new_hits_batch and not stop_event.is_set():
                probe_neighbors(new_hits_batch)

            ckpt["m1_checked"] = sorted(m1_checked)
            ckpt["alive"] = alive_map
            ckpt["sentinelHits"] = sentinel_hits
            _save_checkpoint(checkpoint_path, ckpt)

            elapsed = max(0.1, time.monotonic() - t_m1)
            print(
                f"[stage1-m1] {len(m1_checked)}/{total_m1} checked "
                f"(batch={processed_now}/{len(batch_targets)}, alive={len(alive_map)}, {processed_now / elapsed * 60:.1f} req/min)",
                flush=True,
            )
            if stop_event.is_set():
                break
            if start + chunk_size < len(batch_targets):
                rest = m1_break_sec * random.uniform(0.85, 1.15)
                print(f"[stage1-m1] breather {rest:.1f}s", flush=True)
                time.sleep(rest)

    if stop_event.is_set():
        raise RuntimeError(
            f"M1 circuit breaker tripped at {len(m1_checked)}/{total_m1} "
            f"(batch_done={processed_now}, blocked={blocked_total}). Progress saved to {checkpoint_path}; existing coupons preserved."
        )

    m1_elapsed = max(0.1, time.monotonic() - t_m1)
    if max_m1 > 0:
        print(
            f"[benchmark] M1 batch finished cleanly: {processed_now} checks in {m1_elapsed:.1f}s "
            f"({processed_now / m1_elapsed * 60:.1f} req/min net, total_done={len(m1_checked)}/{total_m1}, alive={len(alive_map)})",
            flush=True,
        )
        return {
            "stage": "m1_batch",
            "checkedInBatch": processed_now,
            "totalChecked": len(m1_checked),
            "totalTarget": total_m1,
            "alive": len(alive_map),
            "elapsedSec": round(m1_elapsed, 1),
            "netReqPerMin": round(processed_now / m1_elapsed * 60, 1),
        }

    # Fetch menu photo catalog right before Stage 2 parsing
    catalog = fetch_menu_catalog()

    # Stage 2: Fetch step_2 HTML only for confirmed alive codes (reuse known records when not refresh_all)
    sorted_alive = sorted(alive_map.keys())
    if not refresh_all:
        for code in sorted_alive:
            if code in existing_by_code and code not in official_map and code not in details_map:
                rec = dict(existing_by_code[code])
                cleaned_desc = rec.get("description", "")
                title = rec.get("title", "")
                rec["itemsSummary"] = _extract_items_summary(cleaned_desc, title)
                rec["tags"] = _extract_tags(f"{title} {cleaned_desc}", rec["itemsSummary"])
                rec["flavors"] = _extract_flavors(f"{title} {cleaned_desc}")
                rec["openFlavor"] = _has_open_flavor(cleaned_desc)
                details_map[code] = rec

    pending_step2 = [c for c in sorted_alive if c not in details_map]
    print(
        f"[stage2-step2] alive={len(sorted_alive)} to_fetch={len(pending_step2)} "
        f"reused={len(details_map)} delay={step2_delay:.2f}+{step2_jitter:.2f}s break={step2_break_every}/{step2_break_sec:.0f}s",
        flush=True,
    )

    consecutive_blocked = 0
    consecutive_unparseable = 0
    t_s2 = time.monotonic()
    for idx, code in enumerate(pending_step2, start=1):
        type_id = alive_map[code]
        status, html_text = _fetch_step2(code, type_id, stop_event, delay=step2_delay, jitter=step2_jitter)
        if status in (403, 429) or status >= 500:
            blocked_total += 1
            consecutive_blocked += 1
            if consecutive_blocked >= CONSECUTIVE_BLOCK_LIMIT:
                ckpt["details"] = details_map
                _save_checkpoint(checkpoint_path, ckpt)
                raise RuntimeError(
                    f"step_2 circuit breaker tripped at {idx}/{len(pending_step2)} "
                    f"(blocked={blocked_total}). Progress saved to {checkpoint_path}; existing coupons preserved."
                )
            continue

        consecutive_blocked = 0
        if status == 200 and html_text:
            parsed = parse_coupon_html(code, html_text, official_map.get(code), catalog, type_id=type_id)
            if parsed:
                consecutive_unparseable = 0
                details_map[code] = parsed
            elif "descTop" in html_text:
                # Valid step_2 template (e.g. variable-price or no-price promo); not a schema outage.
                consecutive_unparseable = 0
            else:
                consecutive_unparseable += 1
                if consecutive_unparseable >= CONSECUTIVE_UNPARSEABLE_LIMIT:
                    ckpt["details"] = details_map
                    _save_checkpoint(checkpoint_path, ckpt)
                    raise RuntimeError(
                        f"step_2 unparseable guard tripped (>= {CONSECUTIVE_UNPARSEABLE_LIMIT} consecutive unparseable HTTP 200 responses) "
                        f"at {idx}/{len(pending_step2)}. Checkpoint saved; existing coupons preserved."
                    )

        if idx % 40 == 0 or idx == len(pending_step2):
            ckpt["details"] = details_map
            _save_checkpoint(checkpoint_path, ckpt)
            elapsed = max(0.1, time.monotonic() - t_s2)
            print(
                f"[stage2-step2] {idx}/{len(pending_step2)} fetched "
                f"(valid={len(details_map)}, {idx / elapsed * 60:.1f} req/min)",
                flush=True,
            )

        if step2_break_every > 0 and idx % step2_break_every == 0 and idx < len(pending_step2):
            _reset_conn()
            rest = step2_break_sec * random.uniform(0.85, 1.15)
            print(f"[stage2-step2] breather {rest:.1f}s (session reset)", flush=True)
            time.sleep(rest)

    final_coupons = [details_map[c] for c in sorted_alive if c in details_map]
    final_coupons.sort(
        key=lambda x: (
            (x["price"] / x["msrp"]) if (x.get("msrp") and x["msrp"] > x["price"]) else 1.0,
            x["price"],
            x["code"],
        )
    )

    if len(final_coupons) < 50 or (existing_coupons and len(final_coupons) < len(existing_coupons) * 0.3):
        raise RuntimeError(
            f"Safety threshold failed: parsed {len(final_coupons)} coupons (previous={len(existing_coupons)}). "
            f"Existing file untouched."
        )

    now_iso = datetime.now(TAIPEI_TZ).isoformat(timespec="seconds")
    existing_disc_codes = {d.get("code") for d in discoveries_doc["discoveries"]}
    for hit_code in sentinel_hits:
        if hit_code in details_map and hit_code not in existing_disc_codes:
            item = details_map[hit_code]
            discoveries_doc["discoveries"].append(
                {
                    "discoveredAt": now_iso,
                    "code": hit_code,
                    "prefixBucket": f"{hit_code[:2]}xxx",
                    "title": item["title"],
                    "price": item["price"],
                }
            )
            existing_disc_codes.add(hit_code)

    discoveries_doc["lastCheckedAt"] = now_iso
    discoveries_doc["totalRandomProbes"] = int(discoveries_doc.get("totalRandomProbes", 0)) + len(sentinel_targets)
    discoveries_path.write_text(json.dumps(discoveries_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    official_count = sum(1 for c in final_coupons if c["source"] == "official")
    hidden_count = len(final_coupons) - official_count

    payload = {
        "updatedAt": now_iso,
        "count": len(final_coupons),
        "officialCount": official_count,
        "hiddenCount": hidden_count,
        "scanStats": {
            "mode": mode,
            "coreProbed": len(core_targets),
            "randomOutOfRangeProbed": len(sentinel_targets),
            "outOfRangeHits": sentinel_hits,
            "m1Workers": m1_workers,
            "m1Delay": m1_delay,
            "m1Jitter": m1_jitter,
            "m1BreakEvery": m1_break_every,
            "m1BreakSec": m1_break_sec,
            "step2Delay": step2_delay,
            "step2Jitter": step2_jitter,
            "step2BreakEvery": step2_break_every,
            "step2BreakSec": step2_break_sec,
        },
        "coupons": final_coupons,
    }

    coupons_path.parent.mkdir(parents=True, exist_ok=True)
    coupons_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    if checkpoint_path.exists():
        checkpoint_path.unlink()

    print(
        f"[done] saved {len(final_coupons)} coupons "
        f"(official={official_count}, hidden={hidden_count}, "
        f"out_of_range_hits={len(sentinel_hits)}) -> {coupons_path}",
        flush=True,
    )
    return payload
