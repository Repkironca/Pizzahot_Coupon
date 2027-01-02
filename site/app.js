const DATA_URL = './data/coupons.json';
const AD_DISMISSED_AT_KEY = 'pizzahot_ad_dismissed_at';
const FAVORITES_KEY = 'pizzahot_favorites';
const BATCH_SIZE = 36;

const CRUST_OPTIONS = ['芝心', '鬆厚', '個人薄披薩', '個人軟歐披薩', '火山熔岩'];
const EXTRA_OPTIONS = [
  { id: '薯金幣', label: '薯金幣' },
  { id: '德國芝心腸', label: '德國芝心腸' },
  { id: '鱈魚塊', label: '鱈魚塊' },
  { id: '雞柳條', label: '雞柳條' },
  { id: '拼盤', label: '拼盤' },
  { id: '筆管麵', label: '筆管麵' },
  { id: '燉飯', label: '燉飯' }
];

const state = {
  coupons: [],
  updatedAt: null,
  loaded: false,
  search: '',
  size: 'all',
  hiddenOnly: false,
  budget: 'all',
  sort: 'discount',
  favoritesOnly: false,
  tags: new Set(),
  flavors: new Set(),
  flavorMode: 'all',
  includeOpenFlavor: false,
  crusts: new Set(),
  extras: new Set(),
  visibleLimit: BATCH_SIZE,
  favorites: loadFavorites()
};

const moreDraft = {
  flavors: new Set(),
  flavorMode: 'all',
  includeOpenFlavor: false,
  crusts: new Set(),
  extras: new Set()
};

function loadFavorites() {
  try {
    const raw = localStorage.getItem(FAVORITES_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(arr)) return new Set();
    return new Set(arr.filter((v) => typeof v === 'string' && /^\d{4,6}$/.test(v)));
  } catch {
    return new Set();
  }
}

function saveFavorites() {
  try {
    localStorage.setItem(FAVORITES_KEY, JSON.stringify([...state.favorites]));
  } catch {
    // 略過無痕模式寫入限制
  }
}

function getOrderUrl(couponOrCode, fallbackTypeId = 1025) {
  const code = typeof couponOrCode === 'object' ? couponOrCode.code : couponOrCode;
  const typeId =
    (typeof couponOrCode === 'object' ? couponOrCode.typeId : null) || fallbackTypeId;
  return `https://www.pizzahut.com.tw/order/?mode=step_2&type_id=${encodeURIComponent(typeId)}&cno=${encodeURIComponent(code)}`;
}

function getDiscountRatio(coupon) {
  if (!coupon.msrp || coupon.msrp <= coupon.price) return 1;
  return coupon.price / coupon.msrp;
}

function formatTaiwanDiscount(coupon) {
  if (!coupon.msrp || coupon.msrp <= coupon.price) return null;
  const zhe = Math.round((coupon.price / coupon.msrp) * 100) / 10;
  return Number.isInteger(zhe) ? `${zhe}折` : `${zhe.toFixed(1)}折`;
}

function getSavings(coupon) {
  if (!coupon.msrp || coupon.msrp <= coupon.price) return 0;
  return coupon.msrp - coupon.price;
}

function formatUpdatedDate(iso) {
  if (!iso) return '';
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `更新於 ${m[1]}/${m[2]}/${m[3]}` : '';
}

function buildSearchText(coupon) {
  return [
    coupon.code,
    coupon.title,
    coupon.partner,
    coupon.itemsSummary,
    coupon.formula,
    coupon.description,
    Array.isArray(coupon.tags) ? coupon.tags.join(' ') : '',
    Array.isArray(coupon.flavors) ? coupon.flavors.join(' ') : ''
  ]
    .join(' ')
    .toLowerCase();
}

function matchesSelectedTags(coupon) {
  const tags = Array.isArray(coupon.tags) ? coupon.tags : [];
  for (const tag of state.tags) {
    if (!tags.includes(tag)) {
      return false;
    }
  }
  return true;
}

function matchesCrust(coupon, crust) {
  return String(coupon.itemsSummary || '').includes(crust);
}

function matchesExtra(coupon, extra) {
  const summary = String(coupon.itemsSummary || '');
  const desc = String(coupon.description || '').replaceAll('義式培根薯金幣', '');
  if (extra === '拼盤' || extra === '筆管麵' || extra === '燉飯') {
    return summary.includes(extra) || desc.includes(extra);
  }
  return desc.includes(extra);
}

function matchesMoreFilters(coupon, draft = state) {
  if (draft.flavors.size > 0) {
    const couponFlavors = Array.isArray(coupon.flavors) ? coupon.flavors : [];
    const selected = [...draft.flavors];
    const flavorMatched =
      draft.flavorMode === 'any'
        ? selected.some((fl) => couponFlavors.includes(fl))
        : selected.every((fl) => couponFlavors.includes(fl));
    if (!flavorMatched && !(draft.includeOpenFlavor && coupon.openFlavor)) {
      return false;
    }
  }

  if (draft.crusts.size > 0) {
    const selectedCrusts = [...draft.crusts];
    if (!selectedCrusts.some((cr) => matchesCrust(coupon, cr))) {
      return false;
    }
  }

  if (draft.extras.size > 0) {
    for (const ex of draft.extras) {
      if (!matchesExtra(coupon, ex)) {
        return false;
      }
    }
  }

  return true;
}

function getMoreFilterCount(src = state) {
  return src.flavors.size + src.crusts.size + src.extras.size;
}

function getFilteredCoupons(overrideMore = null) {
  const q = state.search.trim().toLowerCase();
  const moreCriteria = overrideMore || state;

  const filtered = state.coupons.filter((c) => {
    if (state.size !== 'all' && c.size !== state.size) return false;
    if (state.hiddenOnly && c.source !== 'hidden') return false;
    if (state.budget !== 'all' && c.price > Number(state.budget)) return false;
    if (state.favoritesOnly && !state.favorites.has(c.code)) return false;

    if (q) {
      const searchableText = buildSearchText(c);
      if (!searchableText.includes(q)) return false;
    }
    if (!matchesSelectedTags(c)) return false;
    if (!matchesMoreFilters(c, moreCriteria)) return false;

    return true;
  });

  filtered.sort((a, b) => {
    switch (state.sort) {
      case 'price-asc':
        return a.price - b.price || getDiscountRatio(a) - getDiscountRatio(b);
      case 'price-desc':
        return b.price - a.price || getDiscountRatio(a) - getDiscountRatio(b);
      case 'savings-desc':
        return getSavings(b) - getSavings(a) || a.price - b.price;
      case 'code-asc':
        return Number(a.code) - Number(b.code);
      case 'discount':
      default:
        return getDiscountRatio(a) - getDiscountRatio(b) || a.price - b.price;
    }
  });

  return filtered;
}

function hasActiveFilters() {
  return (
    state.search.trim() !== '' ||
    state.size !== 'all' ||
    state.hiddenOnly ||
    state.budget !== 'all' ||
    state.favoritesOnly ||
    state.tags.size > 0 ||
    getMoreFilterCount(state) > 0
  );
}

const ALLOWED_COUPON_IMG_HOSTS = new Set(['img.pizzahut.com.tw', 'image.pizzahut.com.tw']);

function sanitizeHttpsUrl(raw, allowedHosts = null) {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  if (!trimmed || trimmed.startsWith('//')) return '';
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return '';
  }
  if (parsed.protocol !== 'https:') return '';
  if (allowedHosts && !allowedHosts.has(parsed.hostname.toLowerCase())) {
    return '';
  }
  return parsed.href;
}

function sanitizeAdImageUrl(raw) {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  if (/^\.\/ads\/[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp|gif)$/i.test(trimmed)) {
    return trimmed;
  }
  return sanitizeHttpsUrl(trimmed);
}

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function renderPricingHtml(coupon, priceClass, msrpClass, discountClass) {
  const priceNum = Number(coupon.price);
  const safePrice = Number.isFinite(priceNum) && priceNum > 0 ? Math.trunc(priceNum) : 0;
  const msrpNum = Number(coupon.msrp);
  const safeMsrp = Number.isFinite(msrpNum) && msrpNum > 0 ? Math.trunc(msrpNum) : 0;
  const discountText =
    safePrice > 0 && safeMsrp > safePrice
      ? formatTaiwanDiscount({ price: safePrice, msrp: safeMsrp })
      : null;
  const msrpHtml =
    safeMsrp > 0 ? `<del class="${msrpClass}">原價 $${safeMsrp}</del>` : '';
  const discountHtml = discountText
    ? `<span class="${discountClass}">${escapeHtml(discountText)}</span>`
    : '';

  return `
    <span class="${priceClass}">$${safePrice}</span>
    ${msrpHtml}
    ${discountHtml}
  `;
}

function renderCard(coupon, index) {
  const isHidden = coupon.source === 'hidden';
  const badgeClass = isHidden ? 'deal-card__badge--hidden' : 'deal-card__badge--official';
  const badgeLabel = isHidden ? '隱藏碼' : '官網';
  const isFav = state.favorites.has(coupon.code);
  const codeEscaped = escapeHtml(coupon.code);
  const titleEscaped = escapeHtml(coupon.title);
  const loadingAttr = index < 6 ? 'eager' : 'lazy';
  const itemsHtml = coupon.itemsSummary
    ? `<p class="deal-card__items">${escapeHtml(coupon.itemsSummary)}</p>`
    : '';

  return `
    <article class="deal-card" role="listitem">
      <div class="deal-card__media">
        <button
          type="button"
          class="deal-card__photo-btn"
          data-detail-code="${codeEscaped}"
          aria-label="查看 ${titleEscaped} 明細"
        >
          <img
            class="deal-card__img"
            src="${escapeHtml(sanitizeHttpsUrl(coupon.image, ALLOWED_COUPON_IMG_HOSTS))}"
            alt="${titleEscaped}"
            width="460"
            height="340"
            loading="${loadingAttr}"
            decoding="async"
          />
        </button>
        <span class="deal-card__badge ${badgeClass}">${badgeLabel}</span>
        <button
          type="button"
          class="deal-card__fav"
          data-fav-code="${codeEscaped}"
          aria-pressed="${isFav ? 'true' : 'false'}"
          aria-label="${isFav ? '取消收藏' : '收藏'} ${codeEscaped}"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <path d="M6 4h12v16l-6-4-6 4V4z" stroke-linejoin="round" />
          </svg>
        </button>
      </div>

      <div class="deal-card__body">
        <div class="deal-card__title-row">
          <button
            type="button"
            class="deal-card__title-btn"
            data-detail-code="${codeEscaped}"
          >${titleEscaped}</button>
          <span class="deal-card__partner">${escapeHtml(coupon.partner || '')}</span>
        </div>

        ${itemsHtml}
        <p class="deal-card__formula">${escapeHtml(coupon.formula || coupon.description || '')}</p>

        <div class="deal-card__price-row">
          ${renderPricingHtml(coupon, 'deal-card__price', 'deal-card__msrp', 'deal-card__discount')}
        </div>

        <div class="deal-card__actions">
          <button
            type="button"
            class="code-copy-btn"
            data-copy-code="${codeEscaped}"
            aria-label="複製優惠碼 ${codeEscaped}"
          >
            <span class="code-copy-btn__code">${codeEscaped}</span>
            <span class="code-copy-btn__label">複製</span>
          </button>

          <button
            type="button"
            class="detail-btn"
            data-detail-code="${codeEscaped}"
          >明細</button>

          <a
            class="order-btn"
            href="${getOrderUrl(coupon)}"
            target="_blank"
            rel="noopener noreferrer"
          >點餐</a>
        </div>
      </div>
    </article>
  `;
}

function renderList(resetLimit = false) {
  if (!state.loaded) return;
  if (resetLimit) state.visibleLimit = BATCH_SIZE;

  const listEl = document.getElementById('coupon-list');
  const emptyState = document.getElementById('empty-state');
  const loadMoreWrap = document.getElementById('load-more-wrap');
  const loadMoreBtn = document.getElementById('load-more-btn');
  const resultCount = document.getElementById('result-count');
  const resetBtn = document.getElementById('reset-filters-btn');
  const favCountEl = document.getElementById('fav-count');

  favCountEl.textContent = String(state.favorites.size);

  const items = getFilteredCoupons();
  resultCount.textContent = `${items.length} 筆`;
  resetBtn.hidden = !hasActiveFilters();

  if (items.length === 0) {
    listEl.innerHTML = '';
    loadMoreWrap.hidden = true;
    emptyState.hidden = false;
    return;
  }

  emptyState.hidden = true;
  const visible = items.slice(0, state.visibleLimit);
  listEl.innerHTML = visible.map((coupon, index) => renderCard(coupon, index)).join('');

  const remaining = items.length - visible.length;
  if (remaining > 0) {
    loadMoreWrap.hidden = false;
    loadMoreBtn.textContent = `顯示更多（還有 ${remaining} 筆）`;
  } else {
    loadMoreWrap.hidden = true;
  }
}

async function copyCouponCode(code) {
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(code);
      ok = true;
    } catch {
      ok = false;
    }
  }
  if (!ok) {
    const textarea = document.createElement('textarea');
    textarea.value = code;
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    try {
      ok = document.execCommand('copy');
    } catch {
      ok = false;
    }
    textarea.remove();
  }

  document.getElementById('sr-status').textContent = ok
    ? `已複製優惠碼 ${code}`
    : `請手動複製優惠碼 ${code}`;

  for (const btn of document.querySelectorAll(`[data-copy-code="${CSS.escape(code)}"]`)) {
    btn.classList.add('is-copied');
    const labelSpan = btn.querySelector('.code-copy-btn__label');
    if (labelSpan) {
      labelSpan.textContent = ok ? '已複製' : code;
      window.setTimeout(() => {
        if (btn.isConnected) {
          btn.classList.remove('is-copied');
          labelSpan.textContent = '複製';
        }
      }, 1500);
    } else {
      const defaultText = `複製代碼 ${code}`;
      btn.textContent = ok ? '已複製！' : defaultText;
      window.setTimeout(() => {
        if (btn.isConnected) {
          btn.classList.remove('is-copied');
          btn.textContent = defaultText;
        }
      }, 1500);
    }
  }
}

function updateMoreFilterIndicators() {
  const moreBtn = document.getElementById('more-filters-btn');
  const activeBar = document.getElementById('active-more-bar');
  const count = getMoreFilterCount(state);

  if (moreBtn) {
    moreBtn.textContent = count > 0 ? `更多 (${count})` : '更多';
    moreBtn.classList.toggle('is-active', count > 0);
  }

  if (!activeBar) return;
  if (count === 0) {
    activeBar.innerHTML = '';
    activeBar.hidden = true;
    return;
  }

  const chips = [];
  if (state.flavors.size > 1) {
    chips.push(
      `<span class="active-more-mode">口味：${state.flavorMode === 'any' ? '任一符合' : '同時包含'}</span>`
    );
  }
  for (const fl of state.flavors) {
    const esc = escapeHtml(fl);
    chips.push(
      `<button type="button" class="active-more-chip" data-remove-kind="flavor" data-remove-value="${esc}" aria-label="移除口味 ${esc}">${esc}<span class="active-more-chip__x" aria-hidden="true">×</span></button>`
    );
  }
  if (state.flavors.size > 0 && state.includeOpenFlavor) {
    chips.push(
      `<button type="button" class="active-more-chip" data-remove-kind="open" data-remove-value="1" aria-label="移除含任選券">含價位任選<span class="active-more-chip__x" aria-hidden="true">×</span></button>`
    );
  }
  for (const cr of state.crusts) {
    const esc = escapeHtml(cr);
    chips.push(
      `<button type="button" class="active-more-chip" data-remove-kind="crust" data-remove-value="${esc}" aria-label="移除餅皮 ${esc}">${esc}<span class="active-more-chip__x" aria-hidden="true">×</span></button>`
    );
  }
  for (const ex of state.extras) {
    const esc = escapeHtml(ex);
    chips.push(
      `<button type="button" class="active-more-chip" data-remove-kind="extra" data-remove-value="${esc}" aria-label="移除條件 ${esc}">${esc}<span class="active-more-chip__x" aria-hidden="true">×</span></button>`
    );
  }

  activeBar.innerHTML = chips.join('');
  activeBar.hidden = false;
}

function getAvailableFlavors() {
  const counts = new Map();
  for (const c of state.coupons) {
    const list = Array.isArray(c.flavors) ? c.flavors : [];
    for (const fl of list) {
      counts.set(fl, (counts.get(fl) || 0) + 1);
    }
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-Hant'));
}

function renderMoreModalDraft() {
  const flavorListEl = document.getElementById('more-flavor-list');
  const crustListEl = document.getElementById('more-crust-list');
  const extraListEl = document.getElementById('more-extra-list');
  const openCheckbox = document.getElementById('more-include-open');
  const applyBtn = document.getElementById('more-apply-btn');

  for (const btn of document.querySelectorAll('[data-flavor-mode]')) {
    const active = btn.dataset.flavorMode === moreDraft.flavorMode;
    btn.classList.toggle('is-active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  }

  if (openCheckbox) {
    openCheckbox.checked = moreDraft.includeOpenFlavor;
  }

  if (flavorListEl) {
    const flavorEntries = getAvailableFlavors();
    flavorListEl.innerHTML = flavorEntries
      .map(([name, count]) => {
        const esc = escapeHtml(name);
        const pressed = moreDraft.flavors.has(name) ? 'true' : 'false';
        return `<button type="button" class="more-chip" data-more-kind="flavor" data-more-value="${esc}" aria-pressed="${pressed}"><span>${esc}</span><span class="more-chip__count">${count}</span></button>`;
      })
      .join('');
  }

  if (crustListEl) {
    crustListEl.innerHTML = CRUST_OPTIONS.map((name) => {
      const count = state.coupons.filter((c) => matchesCrust(c, name)).length;
      if (count === 0) return '';
      const esc = escapeHtml(name);
      const pressed = moreDraft.crusts.has(name) ? 'true' : 'false';
      return `<button type="button" class="more-chip" data-more-kind="crust" data-more-value="${esc}" aria-pressed="${pressed}"><span>${esc}</span><span class="more-chip__count">${count}</span></button>`;
    }).join('');
  }

  if (extraListEl) {
    extraListEl.innerHTML = EXTRA_OPTIONS.map(({ id, label }) => {
      const count = state.coupons.filter((c) => matchesExtra(c, id)).length;
      if (count === 0) return '';
      const idEsc = escapeHtml(id);
      const labelEsc = escapeHtml(label);
      const pressed = moreDraft.extras.has(id) ? 'true' : 'false';
      return `<button type="button" class="more-chip" data-more-kind="extra" data-more-value="${idEsc}" aria-pressed="${pressed}"><span>${labelEsc}</span><span class="more-chip__count">${count}</span></button>`;
    }).join('');
  }

  if (applyBtn) {
    const previewCount = state.loaded ? getFilteredCoupons(moreDraft).length : 0;
    applyBtn.textContent = state.loaded ? `套用篩選（符合 ${previewCount} 筆）` : '套用篩選';
  }
}

function openMoreFilterModal() {
  const dialog = document.getElementById('more-filter-modal');
  const moreBtn = document.getElementById('more-filters-btn');
  if (!dialog) return;

  moreDraft.flavors = new Set(state.flavors);
  moreDraft.flavorMode = state.flavorMode;
  moreDraft.includeOpenFlavor = state.includeOpenFlavor;
  moreDraft.crusts = new Set(state.crusts);
  moreDraft.extras = new Set(state.extras);

  renderMoreModalDraft();
  dialog.removeAttribute('data-closing');
  if (moreBtn) moreBtn.setAttribute('aria-expanded', 'true');
  if (!dialog.open) {
    dialog.showModal();
  }
}

function resetAllFilters() {
  state.search = '';
  state.size = 'all';
  state.hiddenOnly = false;
  state.budget = 'all';
  state.favoritesOnly = false;
  state.tags.clear();
  state.flavors.clear();
  state.flavorMode = 'all';
  state.includeOpenFlavor = false;
  state.crusts.clear();
  state.extras.clear();

  document.getElementById('search-input').value = '';
  document.getElementById('hidden-only-checkbox').checked = false;
  document.getElementById('budget-select').value = 'all';
  document.getElementById('favorites-toggle').setAttribute('aria-pressed', 'false');

  for (const btn of document.querySelectorAll('.size-tab')) {
    const active = btn.dataset.size === 'all';
    btn.classList.toggle('is-active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  }

  for (const btn of document.querySelectorAll('.tag-btn[data-tag]')) {
    btn.setAttribute('aria-pressed', 'false');
  }

  updateMoreFilterIndicators();
  renderList(true);
}

/* =========================================================
   原生 Top-Layer 彈窗控制（Modern Web Guidance）
   ========================================================= */
let supportsDisplayTransition;
function canTransitionDisplay() {
  if (supportsDisplayTransition !== undefined) return supportsDisplayTransition;
  if (!window.CSS?.supports?.('transition-behavior', 'allow-discrete') || !document.body) {
    return false;
  }
  const probe = document.createElement('div');
  probe.style.cssText = 'transition: display 1s allow-discrete !important; display: block;';
  document.body.appendChild(probe);
  getComputedStyle(probe).display;
  probe.style.display = 'none';
  supportsDisplayTransition = getComputedStyle(probe).display === 'block';
  probe.remove();
  return supportsDisplayTransition;
}

function supportsTopLayerExit() {
  return Boolean(window.CSS?.supports?.('overlay', 'auto')) && canTransitionDisplay();
}

async function closeTopLayer(dialog) {
  if (!dialog.open) return;
  if (!supportsTopLayerExit()) {
    dialog.setAttribute('data-closing', '');
    const animations = dialog.getAnimations({ subtree: true });
    if (animations.length > 0) {
      await Promise.race([
        Promise.allSettled(animations.map((a) => a.finished)),
        new Promise((resolve) => setTimeout(resolve, 600))
      ]);
    }
    if (!dialog.hasAttribute('data-closing')) return;
    dialog.removeAttribute('data-closing');
  }
  dialog.close();
}

function setupModalBehavior(dialog, onClosed) {
  dialog.addEventListener('close', () => {
    dialog.returnValue = '';
    if (onClosed) onClosed();
  });

  dialog.addEventListener('cancel', (event) => {
    event.preventDefault();
    closeTopLayer(dialog);
  });

  for (const form of dialog.querySelectorAll('form[method="dialog"]')) {
    form.addEventListener('submit', (event) => {
      if (!supportsTopLayerExit()) {
        event.preventDefault();
        closeTopLayer(dialog);
      }
    });
  }

  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    dialog.addEventListener('pointerdown', (e) => {
      pressedOutside = outside(e);
    });
    dialog.addEventListener('pointerup', (e) => {
      if (pressedOutside && outside(e)) {
        closeTopLayer(dialog);
      }
      pressedOutside = false;
    });
  }
}

let lastAdIndex = -1;

function getAdConfig() {
  const cfg = window.PIZZAHOT_AD_CONFIG || {};
  const mode =
    cfg.displayMode === 'once' || cfg.displayMode === 'cooldown'
      ? cfg.displayMode
      : 'every-load';
  return {
    enabled: cfg.enabled !== false,
    displayMode: mode,
    cooldownHours: Number(cfg.cooldownHours || 24),
    imageUrl: typeof cfg.imageUrl === 'string' ? cfg.imageUrl.trim() : '',
    targetUrl: typeof cfg.targetUrl === 'string' ? cfg.targetUrl.trim() : '',
    altText: cfg.altText || '推薦優惠活動',
    priceText: typeof cfg.priceText === 'string' ? cfg.priceText.trim() : '',
    ads: Array.isArray(cfg.ads) ? cfg.ads : [],
    noteLines: Array.isArray(cfg.noteLines) ? cfg.noteLines : [],
    placeholderText:
      cfg.placeholderText || '創作者認為這裡應該放一個廣告，但她還沒找到廣告：（'
  };
}

function pickRandomAd(cfg) {
  const validAds = (Array.isArray(cfg.ads) ? cfg.ads : []).filter(
    (item) => item && typeof item.imageUrl === 'string' && item.imageUrl.trim() !== ''
  );
  if (validAds.length > 0) {
    let idx = Math.floor(Math.random() * validAds.length);
    if (validAds.length > 1 && idx === lastAdIndex) {
      idx = (idx + 1 + Math.floor(Math.random() * (validAds.length - 1))) % validAds.length;
    }
    lastAdIndex = idx;
    return validAds[idx];
  }
  if (cfg.imageUrl) {
    return {
      imageUrl: cfg.imageUrl,
      targetUrl: cfg.targetUrl,
      altText: cfg.altText,
      priceText: cfg.priceText || ''
    };
  }
  return null;
}

function shouldShowAdOnLoad(cfg) {
  const params = new URLSearchParams(window.location.search);
  if (params.get('preview_ad') === '1') return true;
  if (!cfg.enabled) return false;
  if (cfg.displayMode === 'every-load') return true;

  try {
    const saved = localStorage.getItem(AD_DISMISSED_AT_KEY);
    if (!saved) return true;
    if (cfg.displayMode === 'once') return false;
    const elapsedMs = Date.now() - Number(saved);
    return !Number.isFinite(elapsedMs) || elapsedMs >= cfg.cooldownHours * 3600_000;
  } catch {
    return true;
  }
}

function renderAdContent(cfg) {
  const slot = document.getElementById('ad-modal-slot');
  const shopLink = document.getElementById('ad-modal-shop-link');
  if (!slot) return;

  const ad = pickRandomAd(cfg);
  if (ad) {
    const imgUrl = sanitizeAdImageUrl(ad.imageUrl);
    const targetUrl = sanitizeHttpsUrl(ad.targetUrl);
    if (!imgUrl) {
      slot.innerHTML = `
        <div class="ad-modal__media--blank">
          <p class="ad-modal__thunder">${escapeHtml(cfg.placeholderText)}</p>
        </div>
      `;
      if (shopLink) shopLink.hidden = true;
      return;
    }
    const altText = ad.altText || cfg.altText || '推薦優惠活動';
    const priceText = typeof ad.priceText === 'string' ? ad.priceText.trim() : '';

    const imgHtml = `<img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(altText)}" width="713" height="713" decoding="async" />`;
    const mediaInner = targetUrl
      ? `<a class="ad-modal__link" href="${escapeHtml(targetUrl)}" target="_blank" rel="noopener noreferrer sponsored">${imgHtml}</a>`
      : imgHtml;

    const priceLineHtml = priceText
      ? `<p class="ad-modal__price-note">這是真的蝦皮連結啦 🐈 上次查到的售價是 <strong>${escapeHtml(priceText)}</strong></p>`
      : '';
    const noteLinesHtml = (Array.isArray(cfg.noteLines) ? cfg.noteLines : [])
      .filter((line) => typeof line === 'string' && line.trim() !== '')
      .map((line) => `<p class="ad-modal__sub-note">${escapeHtml(line)}</p>`)
      .join('');
    const captionHtml =
      priceLineHtml || noteLinesHtml
        ? `<div class="ad-modal__caption">${priceLineHtml}${noteLinesHtml}</div>`
        : '';

    slot.innerHTML = `<div class="ad-modal__media--image">${mediaInner}</div>${captionHtml}`;
    if (shopLink) {
      if (targetUrl) {
        shopLink.href = targetUrl;
        shopLink.hidden = false;
      } else {
        shopLink.hidden = true;
      }
    }
    return;
  }

  slot.innerHTML = `
    <div class="ad-modal__media--blank">
      <p class="ad-modal__thunder">${escapeHtml(cfg.placeholderText)}</p>
    </div>
  `;
  if (shopLink) {
    shopLink.hidden = true;
  }
}

function initAdModal() {
  const dialog = document.getElementById('ad-modal');
  if (!dialog) return;

  const cfg = getAdConfig();
  renderAdContent(cfg);

  setupModalBehavior(dialog, () => {
    const latestCfg = getAdConfig();
    if (latestCfg.displayMode === 'every-load') return;
    try {
      localStorage.setItem(AD_DISMISSED_AT_KEY, String(Date.now()));
    } catch {
      // 略過無痕模式錯誤
    }
  });

  if (shouldShowAdOnLoad(cfg)) {
    dialog.showModal();
  }

  // 離開頁面後按「上一頁」從 bfcache 恢復時，重新顯示進站廣告
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    const latestCfg = getAdConfig();
    const detailDialog = document.getElementById('detail-modal');
    if (
      latestCfg.enabled &&
      latestCfg.displayMode === 'every-load' &&
      !dialog.open &&
      !detailDialog?.open
    ) {
      renderAdContent(latestCfg);
      dialog.removeAttribute('data-closing');
      dialog.showModal();
    }
  });

  document.getElementById('replay-ad-btn')?.addEventListener('click', () => {
    try {
      localStorage.removeItem(AD_DISMISSED_AT_KEY);
    } catch {
      // ignore
    }
    renderAdContent(getAdConfig());
    dialog.removeAttribute('data-closing');
    if (!dialog.open) {
      dialog.showModal();
    }
  });
}

function openDetailModal(code) {
  const coupon = state.coupons.find((c) => c.code === code);
  const dialog = document.getElementById('detail-modal');
  if (!coupon || !dialog) return;

  const isHidden = coupon.source === 'hidden';
  const tagClass = isHidden ? 'detail-summary__tag--hidden' : 'detail-summary__tag--official';
  const tagLabel = isHidden ? '隱藏碼' : '官網活動';
  const titleEl = document.getElementById('detail-modal-title');
  const bodyEl = document.getElementById('detail-modal-body');
  const footerEl = document.getElementById('detail-modal-footer');

  titleEl.textContent = coupon.title;

  const deliveryHtml = coupon.delivery
    ? `<span class="detail-summary__delivery">${escapeHtml(coupon.delivery)}</span>`
    : '';
  const itemsHtml = coupon.itemsSummary
    ? `<p class="detail-summary__items">${escapeHtml(coupon.itemsSummary)}</p>`
    : '';

  bodyEl.innerHTML = `
    <div class="detail-summary">
      <img
        class="detail-summary__img"
        src="${escapeHtml(sanitizeHttpsUrl(coupon.image, ALLOWED_COUPON_IMG_HOSTS))}"
        alt="${escapeHtml(coupon.title)}"
        width="124"
        height="93"
      />
      <div class="detail-summary__info">
        <div class="detail-summary__meta">
          <span class="detail-summary__tag ${tagClass}">${tagLabel}</span>
          <span>${escapeHtml(coupon.partner || '')}</span>
          <span>代碼 ${escapeHtml(coupon.code)}</span>
          ${deliveryHtml}
        </div>
        ${itemsHtml}
        <div class="detail-summary__pricing">
          ${renderPricingHtml(coupon, 'deal-card__price', 'deal-card__msrp', 'deal-card__discount')}
        </div>
      </div>
    </div>

    <div class="detail-desc-section">
      <h3 class="detail-desc-section__label">套餐內容與說明</h3>
      <p class="detail-desc-section__text">${escapeHtml(coupon.description || coupon.formula || '')}</p>
    </div>
  `;

  footerEl.innerHTML = `
    <button
      type="button"
      class="detail-modal__copy-btn"
      data-copy-code="${escapeHtml(coupon.code)}"
    >複製代碼 ${escapeHtml(coupon.code)}</button>
    <a
      class="detail-modal__order-btn"
      href="${getOrderUrl(coupon)}"
      target="_blank"
      rel="noopener noreferrer"
    >前往官網點餐</a>
  `;

  dialog.removeAttribute('data-closing');
  if (!dialog.open) {
    dialog.showModal();
  }
}

async function loadCouponsData() {
  const loadingEl = document.getElementById('loading-state');
  const errorEl = document.getElementById('error-state');
  const updatedEl = document.getElementById('updated-at');
  const listEl = document.getElementById('coupon-list');
  const hasPrerendered = Boolean(listEl && listEl.children && listEl.children.length > 0);

  if (!hasPrerendered) {
    loadingEl.hidden = false;
  }
  errorEl.hidden = true;

  try {
    const res = await fetch(DATA_URL, { cache: 'no-cache' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    state.coupons = Array.isArray(payload.coupons) ? payload.coupons : [];
    state.updatedAt = payload.updatedAt || null;
    state.loaded = true;

    const updatedText = formatUpdatedDate(state.updatedAt);
    if (updatedText) {
      updatedEl.textContent = updatedText;
      updatedEl.hidden = false;
    }

    loadingEl.hidden = true;
    renderList(true);
  } catch {
    loadingEl.hidden = true;
    if (!hasPrerendered) {
      errorEl.hidden = false;
      document.getElementById('result-count').textContent = '載入失敗';
    }
  }
}

function bindEvents() {
  document.getElementById('search-input').addEventListener('input', (e) => {
    state.search = e.target.value;
    renderList(true);
  });

  for (const btn of document.querySelectorAll('.size-tab')) {
    btn.addEventListener('click', () => {
      state.size = btn.dataset.size;
      for (const other of document.querySelectorAll('.size-tab')) {
        const active = other === btn;
        other.classList.toggle('is-active', active);
        other.setAttribute('aria-pressed', active ? 'true' : 'false');
      }
      renderList(true);
    });
  }

  document.getElementById('hidden-only-checkbox').addEventListener('change', (e) => {
    state.hiddenOnly = e.target.checked;
    renderList(true);
  });

  document.getElementById('budget-select').addEventListener('change', (e) => {
    state.budget = e.target.value;
    renderList(true);
  });

  document.getElementById('sort-select').addEventListener('change', (e) => {
    state.sort = e.target.value;
    renderList(true);
  });

  for (const btn of document.querySelectorAll('.tag-btn[data-tag]')) {
    btn.addEventListener('click', () => {
      const tag = btn.dataset.tag;
      if (state.tags.has(tag)) {
        state.tags.delete(tag);
        btn.setAttribute('aria-pressed', 'false');
      } else {
        state.tags.add(tag);
        btn.setAttribute('aria-pressed', 'true');
      }
      renderList(true);
    });
  }

  const moreBtn = document.getElementById('more-filters-btn');
  if (moreBtn) {
    moreBtn.addEventListener('click', openMoreFilterModal);
  }

  const activeMoreBar = document.getElementById('active-more-bar');
  if (activeMoreBar) {
    activeMoreBar.addEventListener('click', (e) => {
      const chip = e.target.closest('[data-remove-kind]');
      if (!chip) return;
      const kind = chip.dataset.removeKind;
      const value = chip.dataset.removeValue;
      if (kind === 'flavor') state.flavors.delete(value);
      else if (kind === 'open') state.includeOpenFlavor = false;
      else if (kind === 'crust') state.crusts.delete(value);
      else if (kind === 'extra') state.extras.delete(value);
      updateMoreFilterIndicators();
      renderList(true);
    });
  }

  const favToggle = document.getElementById('favorites-toggle');
  favToggle.addEventListener('click', () => {
    state.favoritesOnly = !state.favoritesOnly;
    favToggle.setAttribute('aria-pressed', state.favoritesOnly ? 'true' : 'false');
    renderList(true);
  });

  document.getElementById('reset-filters-btn').addEventListener('click', resetAllFilters);
  document.getElementById('empty-reset-btn').addEventListener('click', resetAllFilters);
  document.getElementById('retry-load-btn').addEventListener('click', loadCouponsData);

  document.getElementById('load-more-btn').addEventListener('click', () => {
    state.visibleLimit += BATCH_SIZE;
    renderList(false);
  });

  document.getElementById('coupon-list').addEventListener('click', (e) => {
    const copyTrigger = e.target.closest('[data-copy-code]');
    if (copyTrigger) {
      copyCouponCode(copyTrigger.dataset.copyCode);
      return;
    }

    const detailTrigger = e.target.closest('[data-detail-code]');
    if (detailTrigger) {
      openDetailModal(detailTrigger.dataset.detailCode);
      return;
    }

    const favTrigger = e.target.closest('[data-fav-code]');
    if (favTrigger) {
      const code = favTrigger.dataset.favCode;
      if (state.favorites.has(code)) {
        state.favorites.delete(code);
      } else {
        state.favorites.add(code);
      }
      saveFavorites();
      renderList(false);
    }
  });

  const detailDialog = document.getElementById('detail-modal');
  if (detailDialog) {
    setupModalBehavior(detailDialog);
    detailDialog.addEventListener('click', (e) => {
      const copyTrigger = e.target.closest('[data-copy-code]');
      if (copyTrigger) {
        copyCouponCode(copyTrigger.dataset.copyCode);
      }
    });
  }

  const moreDialog = document.getElementById('more-filter-modal');
  if (moreDialog) {
    setupModalBehavior(moreDialog, () => {
      const btn = document.getElementById('more-filters-btn');
      if (btn) btn.setAttribute('aria-expanded', 'false');
    });

    moreDialog.addEventListener('click', (e) => {
      const modeBtn = e.target.closest('[data-flavor-mode]');
      if (modeBtn) {
        moreDraft.flavorMode = modeBtn.dataset.flavorMode;
        renderMoreModalDraft();
        return;
      }

      const chip = e.target.closest('[data-more-kind]');
      if (chip) {
        const kind = chip.dataset.moreKind;
        const value = chip.dataset.moreValue;
        const targetSet =
          kind === 'flavor'
            ? moreDraft.flavors
            : kind === 'crust'
              ? moreDraft.crusts
              : moreDraft.extras;
        if (targetSet.has(value)) targetSet.delete(value);
        else targetSet.add(value);
        renderMoreModalDraft();
      }
    });

    const openCheckbox = document.getElementById('more-include-open');
    if (openCheckbox) {
      openCheckbox.addEventListener('change', (e) => {
        moreDraft.includeOpenFlavor = e.target.checked;
        renderMoreModalDraft();
      });
    }

    const clearBtn = document.getElementById('more-clear-btn');
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        moreDraft.flavors.clear();
        moreDraft.flavorMode = 'all';
        moreDraft.includeOpenFlavor = false;
        moreDraft.crusts.clear();
        moreDraft.extras.clear();
        renderMoreModalDraft();
      });
    }

    const applyBtn = document.getElementById('more-apply-btn');
    if (applyBtn) {
      applyBtn.addEventListener('click', () => {
        state.flavors = new Set(moreDraft.flavors);
        state.flavorMode = moreDraft.flavorMode;
        state.includeOpenFlavor = moreDraft.includeOpenFlavor;
        state.crusts = new Set(moreDraft.crusts);
        state.extras = new Set(moreDraft.extras);
        updateMoreFilterIndicators();
        renderList(true);
        closeTopLayer(moreDialog);
      });
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  bindEvents();
  initAdModal();
  loadCouponsData();
});
