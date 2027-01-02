"""Static pre-renderer (SSG) for Pizzahot_Coupon site/index.html and site/sitemap.xml.

Reads site/data/coupons.json and injects:
- Updated date & result count metadata
- Top 36 default-sorted coupon cards directly into #coupon-list
- Hidden #loading-state and accurate #load-more-wrap state
- Collapsible <details class="seo-catalog"> listing all active coupons in raw HTML
- Matching <lastmod> dates in site/sitemap.xml

Uses Python standard library only and is strictly idempotent.
"""

from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

BATCH_SIZE = 36
_ALLOWED_IMG_HOSTS = {"img.pizzahut.com.tw", "image.pizzahut.com.tw"}


def _safe_pizzahut_img(url: Any) -> str:
    raw = "" if url is None else str(url).strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except ValueError:
        return ""
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() not in _ALLOWED_IMG_HOSTS:
        return ""
    return raw


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _get_order_url(coupon: dict[str, Any], fallback_type_id: int = 1025) -> str:
    code = quote(str(coupon.get("code", "")), safe="")
    type_id = quote(str(coupon.get("typeId") or fallback_type_id), safe="")
    return f"https://www.pizzahut.com.tw/order/?mode=step_2&type_id={type_id}&cno={code}"


def _discount_ratio(coupon: dict[str, Any]) -> float:
    msrp = coupon.get("msrp")
    price = coupon.get("price") or 0
    if not msrp or msrp <= price:
        return 1.0
    return float(price) / float(msrp)


def _format_taiwan_discount(coupon: dict[str, Any]) -> str | None:
    msrp = coupon.get("msrp")
    price = coupon.get("price") or 0
    if not msrp or msrp <= price:
        return None
    # Match JS Math.round((price / msrp) * 100) / 10
    zhe = math.floor((float(price) / float(msrp)) * 100.0 + 0.5) / 10.0
    return f"{int(zhe)}折" if zhe.is_integer() else f"{zhe:.1f}折"


def _render_pricing_html(coupon: dict[str, Any]) -> str:
    discount_text = _format_taiwan_discount(coupon)
    msrp = coupon.get("msrp")
    msrp_html = f'<del class="deal-card__msrp">原價 ${_esc(msrp)}</del>' if msrp else ""
    discount_html = (
        f'<span class="deal-card__discount">{_esc(discount_text)}</span>'
        if discount_text
        else ""
    )
    return (
        f'<span class="deal-card__price">${_esc(coupon.get("price", ""))}</span>'
        f"{msrp_html}{discount_html}"
    )


def _render_card(coupon: dict[str, Any], index: int) -> str:
    is_hidden = coupon.get("source") == "hidden"
    badge_class = "deal-card__badge--hidden" if is_hidden else "deal-card__badge--official"
    badge_label = "隱藏碼" if is_hidden else "官網"
    code_esc = _esc(coupon.get("code", ""))
    title_esc = _esc(coupon.get("title", ""))
    img_esc = _esc(_safe_pizzahut_img(coupon.get("image", "")))
    partner_esc = _esc(coupon.get("partner") or "")
    loading_attr = "eager" if index < 6 else "lazy"
    items_summary = coupon.get("itemsSummary") or ""
    items_html = (
        f'<p class="deal-card__items">{_esc(items_summary)}</p>' if items_summary else ""
    )
    formula_esc = _esc(coupon.get("formula") or coupon.get("description") or "")
    order_url = _esc(_get_order_url(coupon))
    pricing_html = _render_pricing_html(coupon)

    return (
        f'<article class="deal-card" role="listitem">'
        f'<div class="deal-card__media">'
        f'<button type="button" class="deal-card__photo-btn" data-detail-code="{code_esc}" aria-label="查看 {title_esc} 明細">'
        f'<img class="deal-card__img" src="{img_esc}" alt="{title_esc}" width="460" height="340" loading="{loading_attr}" decoding="async" />'
        f"</button>"
        f'<span class="deal-card__badge {badge_class}">{badge_label}</span>'
        f'<button type="button" class="deal-card__fav" data-fav-code="{code_esc}" aria-pressed="false" aria-label="收藏 {code_esc}">'
        f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
        f'<path d="M6 4h12v16l-6-4-6 4V4z" stroke-linejoin="round" />'
        f"</svg>"
        f"</button>"
        f"</div>"
        f'<div class="deal-card__body">'
        f'<div class="deal-card__title-row">'
        f'<button type="button" class="deal-card__title-btn" data-detail-code="{code_esc}">{title_esc}</button>'
        f'<span class="deal-card__partner">{partner_esc}</span>'
        f"</div>"
        f"{items_html}"
        f'<p class="deal-card__formula">{formula_esc}</p>'
        f'<div class="deal-card__price-row">{pricing_html}</div>'
        f'<div class="deal-card__actions">'
        f'<button type="button" class="code-copy-btn" data-copy-code="{code_esc}" aria-label="複製優惠碼 {code_esc}">'
        f'<span class="code-copy-btn__code">{code_esc}</span>'
        f'<span class="code-copy-btn__label">複製</span>'
        f"</button>"
        f'<button type="button" class="detail-btn" data-detail-code="{code_esc}">明細</button>'
        f'<a class="order-btn" href="{order_url}" target="_blank" rel="noopener noreferrer">點餐</a>'
        f"</div>"
        f"</div>"
        f"</article>"
    )


def _render_catalog(coupons: list[dict[str, Any]], updated_slash: str) -> str:
    total = len(coupons)
    items: list[str] = []
    for c in coupons:
        code_esc = _esc(c.get("code", ""))
        title_esc = _esc(c.get("title", ""))
        detail_esc = _esc(c.get("itemsSummary") or c.get("formula") or "")
        price_esc = _esc(c.get("price", ""))
        items.append(
            f'<li class="seo-catalog__item">'
            f'<span class="seo-catalog__code">{code_esc}</span> '
            f'{title_esc}｜{detail_esc}（<span class="seo-catalog__price">${price_esc}</span>）'
            f"</li>"
        )
    date_note = f"（更新於 {_esc(updated_slash)}）" if updated_slash else ""
    return (
        f'<details class="seo-catalog">'
        f'<summary class="seo-catalog__summary">檢視全部 {total} 筆必勝客優惠碼文字清單{date_note}</summary>'
        f'<ul class="seo-catalog__list">{"".join(items)}</ul>'
        f"</details>"
    )


def _replace_marker(content: str, name: str, replacement: str) -> str:
    start = f"<!-- SSG:{name}:START -->"
    end = f"<!-- SSG:{name}:END -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    new_block = f"{start}{replacement}{end}"
    updated, count = pattern.subn(lambda _: new_block, content, count=1)
    if count != 1:
        raise RuntimeError(f"Expected exactly 1 SSG marker block for {name}, found {count}")
    return updated


def _extract_dates(updated_at: str | None) -> tuple[str, str]:
    if not updated_at:
        return "", ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(updated_at))
    if not m:
        return "", ""
    iso_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    slash_date = f"{m.group(1)}/{m.group(2)}/{m.group(3)}"
    return iso_date, slash_date


def prerender_site(project_root: Path) -> dict[str, int | str]:
    data_path = project_root / "site" / "data" / "coupons.json"
    index_path = project_root / "site" / "index.html"
    sitemap_path = project_root / "site" / "sitemap.xml"

    payload = json.loads(data_path.read_text(encoding="utf-8"))
    raw_coupons = payload.get("coupons") or []
    coupons = sorted(
        raw_coupons,
        key=lambda c: (_discount_ratio(c), int(c.get("price") or 0)),
    )
    total = len(coupons)
    iso_date, slash_date = _extract_dates(payload.get("updatedAt"))

    updated_span = (
        f'<span id="updated-at" class="updated-at">更新於 {_esc(slash_date)}</span>'
        if slash_date
        else '<span id="updated-at" class="updated-at" hidden></span>'
    )
    meta_html = (
        f"\n          {updated_span}"
        f'\n          <span id="result-count" class="result-count">{total} 筆</span>\n          '
    )
    loading_html = '<div id="loading-state" class="loading-state" hidden>正在載入最新優惠券…</div>'

    visible = coupons[:BATCH_SIZE]
    cards_html = "\n".join(_render_card(c, idx) for idx, c in enumerate(visible))

    remaining = total - len(visible)
    if remaining > 0:
        load_more_html = (
            '<div id="load-more-wrap" class="load-more-wrap">'
            f'<button type="button" id="load-more-btn" class="load-more-btn">顯示更多（還有 {remaining} 筆）</button>'
            "</div>"
        )
    else:
        load_more_html = (
            '<div id="load-more-wrap" class="load-more-wrap" hidden>'
            '<button type="button" id="load-more-btn" class="load-more-btn"></button>'
            "</div>"
        )

    catalog_html = _render_catalog(coupons, slash_date)

    index_html = index_path.read_text(encoding="utf-8")
    index_html = _replace_marker(index_html, "META", meta_html)
    index_html = _replace_marker(index_html, "LOADING", loading_html)
    index_html = _replace_marker(index_html, "CARDS", cards_html)
    index_html = _replace_marker(index_html, "LOADMORE", load_more_html)
    index_html = _replace_marker(index_html, "CATALOG", catalog_html)
    index_path.write_text(index_html, encoding="utf-8")

    if iso_date and sitemap_path.exists():
        sitemap_xml = sitemap_path.read_text(encoding="utf-8")
        sitemap_xml = re.sub(
            r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>",
            f"<lastmod>{iso_date}</lastmod>",
            sitemap_xml,
        )
        sitemap_path.write_text(sitemap_xml, encoding="utf-8")

    result: dict[str, int | str] = {
        "total": total,
        "prerenderedCards": len(visible),
        "updatedDate": iso_date,
    }
    print(
        f"[prerender] site/index.html updated: cards={len(visible)}, catalog={total}, lastmod={iso_date or 'unchanged'}"
    )
    return result


def main() -> int:
    project_root = Path(__file__).resolve().parent.parent
    prerender_site(project_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
