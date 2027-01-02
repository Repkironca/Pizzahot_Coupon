"""Fetch official Pizza Hut Taiwan menu photos and map them to coupon items."""

from __future__ import annotations

import html
import re
import ssl
import urllib.parse
import urllib.request
from typing import Any

ALLOWED_IMAGE_HOSTS = {"img.pizzahut.com.tw", "image.pizzahut.com.tw"}


def is_allowed_pizzahut_image_url(url: str | None) -> bool:
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and (parsed.hostname or "").lower() in ALLOWED_IMAGE_HOSTS
    )

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MENU_ENDPOINTS: list[tuple[str, str]] = [
    ("regular", "https://www.pizzahut.com.tw/order/?mode=step_2&ct=2"),
    ("personal", "https://www.pizzahut.com.tw/order/?mode=step_2&ct=3"),
    ("sides", "https://www.pizzahut.com.tw/order/?mode=step_2&ct=5"),
    ("sides", "https://www.pizzahut.com.tw/order/?mode=step_2&ct=6"),
]

PROMO_BANNER_KEYWORDS = (
    "$",
    "NT",
    "APP",
    "專屬",
    "半價",
    "買大送大",
    "買小送小",
    "買二送一",
    "買一送一",
    "買A送B",
    "特惠",
    "優惠",
    "零錢包",
    "購物袋",
    "辣椒包",
    "胡椒包",
    "任選",
    "大餐",
    "小套餐",
    "雙人",
    "開飯",
    "開吃",
    "跨年",
    "聖誕",
    "一公尺",
    "6折",
    "折",
)

FALLBACK_CATALOG: dict[str, Any] = {
    "veg": [
        "https://img.pizzahut.com.tw/w460/c32851493cf1a587d9130c079df4b44e.jpg",
        "https://img.pizzahut.com.tw/w460/a7675b436700bfa866ab5c9bd8c77ab9.jpg",
    ],
    "personal": [
        "https://img.pizzahut.com.tw/w460/f022b30b445aa244cd150cdd0a95fdbe.jpg",
        "https://img.pizzahut.com.tw/w460/f94385803db1fecc2fea3728a451bfdc.jpg",
        "https://img.pizzahut.com.tw/w460/0857f21da27237627b2bca43ee918563.jpg",
        "https://img.pizzahut.com.tw/w460/b9305804844de4e180f7735bd01eb727.jpg",
        "https://img.pizzahut.com.tw/w460/9097dc144a16907752e68757d398d72e.jpg",
        "https://img.pizzahut.com.tw/w460/a501ba1985f1a6f29cc5585641a914de.jpg",
        "https://img.pizzahut.com.tw/w460/6dd2a454db10deb755883c2cc74259d9.jpg",
        "https://img.pizzahut.com.tw/w460/4ff3a77e2c9d9a33f968a5513e58de8b.jpg",
    ],
    "regular": [
        "https://img.pizzahut.com.tw/w460/6acb61334d83030856f91a232fe9a5b5.jpg",
        "https://img.pizzahut.com.tw/w460/9484058a54308180d08de196fff1d052.jpg",
        "https://img.pizzahut.com.tw/w460/a9459cd05c8e874f15249fb58c47169c.jpg",
        "https://img.pizzahut.com.tw/w460/5cb275bf17009cb112a12f0b29b9b58a.jpg",
        "https://img.pizzahut.com.tw/w460/a75dbb4aede4a572d02f5301e44084b8.jpg",
        "https://img.pizzahut.com.tw/w460/2aa951ece7f46fb35a9711e7812e56ad.jpg",
        "https://img.pizzahut.com.tw/w460/a29b9344f00587fbc21dc9822e1a52d0.jpg",
        "https://img.pizzahut.com.tw/w460/d95046748039cebe0d30e80057794538.jpg",
    ],
    "sides": [
        "https://img.pizzahut.com.tw/w460/f266c8b24b8be4bd63b11c96eafaf86b.jpg",
        "https://img.pizzahut.com.tw/w460/9ba5c9e7fd1aa836ada05b9fa3f64def.jpg",
        "https://img.pizzahut.com.tw/w460/87e1c97b8c29f03b20844c05c7ced457.jpg",
        "https://img.pizzahut.com.tw/w460/27f303fdc5fff16cb1b3b225128b2b44.jpg",
        "https://img.pizzahut.com.tw/w460/f666c3d46fb77123aa12d434a697ed58.jpg",
    ],
}

BASE_KEYWORDS: dict[str, str] = {
    "和風章魚燒": "https://img.pizzahut.com.tw/w460/6acb61334d83030856f91a232fe9a5b5.jpg",
    "韓式泡菜豬五花": "https://img.pizzahut.com.tw/w460/a9459cd05c8e874f15249fb58c47169c.jpg",
    "鐵板雙牛": "https://img.pizzahut.com.tw/w460/8b8a105129365a119703a8e91f15cd78.jpg",
    "炙燒明太子嫩雞": "https://img.pizzahut.com.tw/w460/9694510b948a01b25b004c574d3982dd.jpg",
    "超級總匯": "https://img.pizzahut.com.tw/w460/9484058a54308180d08de196fff1d052.jpg",
    "火辣辣墨西哥": "https://img.pizzahut.com.tw/w460/a75dbb4aede4a572d02f5301e44084b8.jpg",
    "超級夏威夷": "https://img.pizzahut.com.tw/w460/9aced9f2fd7e7c2c24117be701187398.jpg",
    "彩蔬鮮菇": "https://img.pizzahut.com.tw/w460/c32851493cf1a587d9130c079df4b44e.jpg",
    "熱帶鳳梨海鮮總匯": "https://img.pizzahut.com.tw/w460/5cb275bf17009cb112a12f0b29b9b58a.jpg",
    "醬燒鮮蛤田園": "https://img.pizzahut.com.tw/w460/6ca829167eb0d1fcbfcc4c527dc4ff1d.jpg",
    "四小福": "https://img.pizzahut.com.tw/w460/a29b9344f00587fbc21dc9822e1a52d0.jpg",
    "日式照燒雞": "https://img.pizzahut.com.tw/w460/d95046748039cebe0d30e80057794538.jpg",
    "雙層美式臘腸": "https://img.pizzahut.com.tw/w460/77e79cd8b8bad65c2033545e2caddd75.jpg",
    "炙燒豬肉總匯": "https://img.pizzahut.com.tw/w460/3a90473fad8adeb3c66f6207473d0189.jpg",
    "夏威夷": "https://img.pizzahut.com.tw/w460/2aa951ece7f46fb35a9711e7812e56ad.jpg",
    "黃金雞軟骨": "https://img.pizzahut.com.tw/w460/9ba5c9e7fd1aa836ada05b9fa3f64def.jpg",
    "雞軟骨": "https://img.pizzahut.com.tw/w460/9ba5c9e7fd1aa836ada05b9fa3f64def.jpg",
    "厚燒醬烤": "https://img.pizzahut.com.tw/w460/f266c8b24b8be4bd63b11c96eafaf86b.jpg",
    "BBQ烤雞": "https://img.pizzahut.com.tw/w460/f666c3d46fb77123aa12d434a697ed58.jpg",
    "烤雞": "https://img.pizzahut.com.tw/w460/f666c3d46fb77123aa12d434a697ed58.jpg",
    "酥炸嫩雞球": "https://img.pizzahut.com.tw/w460/87e1c97b8c29f03b20844c05c7ced457.jpg",
    "薯金幣": "https://img.pizzahut.com.tw/w460/27f303fdc5fff16cb1b3b225128b2b44.jpg",
    "德國芝心腸": "https://img.pizzahut.com.tw/w460/b23af931e66c234a35d5ffb4a313d619.jpg",
    "黃金和風鱈魚塊": "https://img.pizzahut.com.tw/w460/f79bc6eaea0a8b7fa834bd02f7749222.jpg",
}


def _fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-TW,zh;q=0.9",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _normalize_dish_name(raw_name: str) -> str:
    name = html.unescape(raw_name).strip()
    name = re.sub(r"\([^)]*\)$", "", name).strip()
    return name


def _is_clean_food_name(name: str) -> bool:
    if not name or len(name) < 2 or len(name) > 18:
        return False
    return not any(bad in name for bad in PROMO_BANNER_KEYWORDS)


def _upgrade_cdn_url(url: str) -> str:
    return re.sub(r"/(?:w230|w736)/", "/w460/", url)


def fetch_menu_catalog() -> dict[str, Any]:
    """Fetch live Pizza Hut menu pages and construct photo lookup maps + pools."""
    catalog: dict[str, Any] = {
        "regular_map": dict(BASE_KEYWORDS),
        "personal_map": {},
        "sides_map": {},
        "pools": {k: list(v) for k, v in FALLBACK_CATALOG.items()},
    }

    img_tag_re = re.compile(r"<img\b[^>]+>", re.IGNORECASE)
    attr_alt_re = re.compile(r'\balt=["\']([^"\']+)["\']', re.IGNORECASE)
    attr_lazy_re = re.compile(
        r'\b(?:data-original|data-src|data-lazy)=["\']'
        r'(https?://img\.pizzahut\.com\.tw/[^"\']+\.(?:jpg|jpeg|png|webp))["\']',
        re.IGNORECASE,
    )
    attr_src_re = re.compile(
        r'\bsrc=["\'](https?://img\.pizzahut\.com\.tw/[^"\']+\.(?:jpg|jpeg|png|webp))["\']',
        re.IGNORECASE,
    )

    for bucket, url in MENU_ENDPOINTS:
        try:
            page = _fetch_html(url)
        except Exception as exc:
            print(f"[menu] warning: failed fetching {url}: {exc}")
            continue

        for tag in img_tag_re.findall(page):
            url_m = attr_lazy_re.search(tag) or attr_src_re.search(tag)
            alt_m = attr_alt_re.search(tag)
            if not url_m or not alt_m:
                continue
            raw_img_url = url_m.group(1)
            if "gray-pizza" in raw_img_url or "/static/" in raw_img_url or "/logo" in raw_img_url:
                continue
            img_url = _upgrade_cdn_url(raw_img_url)
            dish = _normalize_dish_name(alt_m.group(1))
            if not _is_clean_food_name(dish):
                continue

            target_map_key = f"{bucket}_map"
            catalog[target_map_key][dish] = img_url
            if dish.endswith("比薩") and len(dish) > 3:
                catalog[target_map_key].setdefault(dish[:-2], img_url)

            if img_url not in catalog["pools"][bucket]:
                catalog["pools"][bucket].append(img_url)
            if "彩蔬鮮菇" in dish or "松露" in dish:
                if img_url not in catalog["pools"]["veg"]:
                    catalog["pools"]["veg"].append(img_url)

    print(
        f"[menu] loaded regular={len(catalog['regular_map'])} "
        f"personal={len(catalog['personal_map'])} sides={len(catalog['sides_map'])}"
    )
    return catalog


def _collect_keyword_matches(text: str, mapping: dict[str, str]) -> list[str]:
    seen: list[str] = []
    # Match longest flavor names first so '超級夏威夷' takes precedence over '夏威夷'
    for name in sorted(mapping.keys(), key=len, reverse=True):
        if name in text:
            url = mapping[name]
            if url not in seen:
                seen.append(url)
    return seen


def pick_image_for_coupon(
    code: str,
    title: str,
    description: str,
    size: str,
    official_img: str | None,
    og_img: str | None,
    catalog: dict[str, Any],
) -> str:
    """Select the most fitting official Pizza Hut photo for a coupon."""
    if is_allowed_pizzahut_image_url(official_img):
        return official_img.strip()

    if (
        is_allowed_pizzahut_image_url(og_img)
        and "/dynamic/products/" in og_img
        and "default" not in og_img.lower()
        and "logo" not in og_img.lower()
    ):
        return og_img.strip()

    combined = f"{title} {description}"
    code_num = int(code) if code.isdigit() else 0

    if any(veg_kw in combined for veg_kw in ("蛋奶素", "奶素", "全素", "純素", "五辛素")):
        veg_pool = catalog["pools"]["veg"]
        if veg_pool:
            return veg_pool[code_num % len(veg_pool)]

    ordered_maps: list[dict[str, str]]
    if size == "個人餐":
        ordered_maps = [catalog["personal_map"], catalog["regular_map"], catalog["sides_map"]]
        fallback_key = "personal"
    elif size == "副食點心":
        ordered_maps = [catalog["sides_map"], catalog["regular_map"], catalog["personal_map"]]
        fallback_key = "sides"
    else:
        ordered_maps = [catalog["regular_map"], catalog["personal_map"], catalog["sides_map"]]
        fallback_key = "regular"

    for mapping in ordered_maps:
        matches = _collect_keyword_matches(combined, mapping)
        if matches:
            return matches[code_num % len(matches)]

    pool = catalog["pools"].get(fallback_key) or catalog["pools"]["regular"]
    return pool[code_num % len(pool)]
