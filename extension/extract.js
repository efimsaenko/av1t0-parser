// No page scripts, hidden application state or form values are evaluated.
function collect() {
  const selector = '[data-marker="item"],[itemtype$="/Product"],[data-item-id],article[data-id]';
  const canonical = document.querySelector('link[rel="canonical"]')?.href || location.href;
  const detail = document.querySelector('h1') && /_\d+\/?$/.test(new URL(canonical).pathname);
  const rows = new Map();

  function clean(value, max = 256) {
    return String(value ?? '').replace(/\s+/g,' ')
      .replace(/(?<!\d)(?:(?:\+?7|8)[\s(-]*\d{3}|9\d{2})[)\s-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)/g, ' ')
      .replace(/https?:\/\/\S+|\S*@[\w.-]+/gi,' ')
      .trim().slice(0, max);
  }

  function add(data, href, fromDom) {
    let path = '', url = '';
    if (href) {
      try {
        const u = new URL(href, document.baseURI);
        path = u.pathname;
        if (/^https:\/\/(?:(?:www|m)\.)?avito\.ru$/.test(u.origin) && /_\d+\/?$/.test(path))
          url = u.origin + path;
      } catch { /* malformed URL: still allow an independent item ID */ }
    }
    const id = String(data.id || path.match(/_(\d+)\/?$/)?.[1] || '');
    if (!/^\d{1,20}$/.test(id) || !clean(data.title)) return;
    if (detail && !new URL(canonical).pathname.match(new RegExp('_' + id + '/?$'))) return;
    const previous = rows.get(id) || {};
    const row = {id, ...previous};
    for (const [k,v] of Object.entries({...data, url})) {
      if (k === 'id') continue;
      const val = k === 'url' ? url : clean(v, ['description','specs'].includes(k) ? 4096 : 512);
      if (val && (!row[k] || fromDom)) row[k] = val;
    }
    rows.set(id,row);
  }

  const cards = detail ? [document] : document.querySelectorAll(selector);
  for (const c of cards) {
    const read = (...choices) => {
      for (const choice of choices) {
        const nodes = c.querySelectorAll(choice);
        for (const n of nodes) {
          if (detail && n.closest(selector) && !n.closest(selector).querySelector('h1')) continue;
          const val = n.getAttribute('content') || n.getAttribute('datetime') || n.innerText?.trim();
          if (val) return val;
        }
      }
      return '';
    };
    const a = c.querySelector('a[data-marker="item-title"]') ||
      c.querySelector('a[itemprop="url"],a[href*="_"]');
    add({
      id:c.dataset?.itemId || c.dataset?.id,
      title:detail ? read('h1') : read('[data-marker="item-title"]','[itemprop="name"]','h2,h3'),
      price:read('[itemprop="price"]','[data-marker="item-price-value"]','[data-marker="item-price"],[data-marker="item-view/item-price"]'),
      currency:read('[itemprop="priceCurrency"]'),
      city:read('[itemprop="addressLocality"]','[data-marker="item-address"],[data-marker="item-location"],[data-marker="delivery-location"]'),
      region:read('[itemprop="addressRegion"]'),
      district:read('[data-marker="district"]'),
      metro:read('[data-marker="metro"]'),
      published:read('[data-marker="item-date"],[data-marker="item-view/item-date"],time'),
      description:read('[data-marker="item-view/item-description"]','[itemprop="description"],[data-marker="item-description"]'),
      specs:read('[data-marker="item-view/item-params"],[data-marker="item-params"]'),
      seller_type:read('[data-marker="seller-type"]'),
      condition:read('[data-marker="item-condition"]','[itemprop="itemCondition"]'),
      warranty:read('[data-marker="warranty"]'),
      kit:read('[data-marker="kit"]'),
      year:read('[data-marker="year"]'),
      diagonal:read('[data-marker="diagonal"]'),
      seller_rating:read('[data-marker="seller-rating/score"]','[data-marker="seller-rating"] [itemprop="ratingValue"]')
    },detail ? canonical : a?.href,true);
  }

  function visit(o, depth = 0) {
    if (!o || typeof o !== 'object' || depth > 10) return;
    if (Array.isArray(o)) {
      for (const child of o) visit(child, depth + 1);
      return;
    }
    if ([o['@type']].flat().includes('Product')) {
      const offer = Array.isArray(o.offers) ? o.offers[0] : o.offers;
      add({title:o.name, price:offer?.price, currency:offer?.priceCurrency,
        description:o.description, published:o.datePublished},
        o.url || offer?.url || (detail ? canonical : ''),false);
    }
    for (const key of ['@graph','itemListElement','item','mainEntity']) visit(o[key],depth + 1);
  }
  for (const n of document.querySelectorAll('script[type="application/ld+json"]')) {
    if (n.textContent.length > 2000000) continue;
    try { visit(JSON.parse(n.textContent)); } catch { /* malformed optional metadata */ }
  }
  return [...rows.values()];
}
