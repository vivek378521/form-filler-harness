import json
from playwright.sync_api import sync_playwright

INSPECT_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const cssEscape = (v) => (window.CSS && CSS.escape ? CSS.escape(v) : String(v).replace(/[^a-zA-Z0-9_-]/g, '\\$&'));
  const getLabel = (el) => {
    const out = [];
    if (el.id) {
      const l = document.querySelector(`label[for="${cssEscape(el.id)}"]`);
      if (l) out.push(norm(l.innerText || l.textContent));
    }
    const wrap = el.closest('label');
    if (wrap) out.push(norm(wrap.innerText || wrap.textContent));
    if (el.getAttribute('aria-label')) out.push(norm(el.getAttribute('aria-label')));
    if (el.getAttribute('placeholder')) out.push(norm(el.getAttribute('placeholder')));
    // aria-labelledby
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      labelledBy.split(/\s+/).forEach(id => {
        const n = document.getElementById(id);
        if (n) out.push(norm(n.innerText || n.textContent));
      });
    }
    // nearby text heuristic (walk up a few levels for SPA forms like Ashby)
    let node = el.parentElement;
    for (let i=0; i<4 && node; i++) {
      const texts = Array.from(node.querySelectorAll('label, p, span, h1,h2,h3,h4,h5,h6, legend'))
        .map(n => norm(n.innerText || n.textContent))
        .filter(t => t && t.length > 1 && t.length < 160);
      for (const t of texts) out.push(t);
      node = node.parentElement;
    }
    return Array.from(new Set(out.filter(Boolean))).slice(0, 5);
  };
  const selectorFor = (el) => {
    if (el.id) return `#${cssEscape(el.id)}`;
    if (el.name) return `${el.tagName.toLowerCase()}[name="${cssEscape(el.name)}"]`;
    const dataAttrs = ['data-testid','data-test','data-qa','data-cy'];
    for (const a of dataAttrs) {
      const v = el.getAttribute(a);
      if (v) return `${el.tagName.toLowerCase()}[${a}="${cssEscape(v)}"]`;
    }
    // fallback: nth-of-type path (short)
    const parts = [];
    let cur = el;
    while (cur && cur.nodeType === 1 && parts.length < 4) {
      let part = cur.tagName.toLowerCase();
      if (cur.id) { parts.unshift(`#${cssEscape(cur.id)}`); break; }
      const parent = cur.parentElement;
      if (!parent) { parts.unshift(part); break; }
      const same = Array.from(parent.children).filter(c => c.tagName === cur.tagName);
      if (same.length > 1) part += `:nth-of-type(${same.indexOf(cur) + 1})`;
      parts.unshift(part);
      cur = parent;
      if (cur.tagName.toLowerCase() === 'form') { parts.unshift('form'); break; }
    }
    return parts.join(' > ');
  };

  const els = Array.from(document.querySelectorAll('input, textarea, select, button, [role="button"]'));
  const fields = [];
  for (const el of els) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || (tag === 'select' ? 'select' : tag)).toLowerCase();
    if (['hidden','submit','button','image','reset'].includes(type) && tag === 'input') continue;
    const rect = el.getBoundingClientRect();
    const visible = !!(rect.width > 0 && rect.height > 0 && getComputedStyle(el).visibility !== 'hidden');
    const options = tag === 'select' ? Array.from(el.options).map(o => ({value: o.value, label: norm(o.textContent), selected: o.selected})) : undefined;
    const field = {
      tag,
      type,
      name: el.getAttribute('name') || '',
      id: el.id || '',
      selector: selectorFor(el),
      labels: getLabel(el),
      required: el.hasAttribute('required') || el.getAttribute('aria-required') === 'true',
      disabled: el.disabled || false,
      visible,
      value: (el.value || '').slice(0, 200),
      maxlength: el.getAttribute('maxlength') ? Number(el.getAttribute('maxlength')) : null,
      placeholder: el.getAttribute('placeholder') || '',
    };
    if (options) field.options = options.slice(0, 50);
    if (type === 'checkbox' || type === 'radio') field.checked = !!el.checked;
    if (tag === 'button' || (tag === 'input' && ['submit'].includes(type))) {
      field.text = norm(el.innerText || el.textContent || el.value);
    }
    fields.push(field);
  }

  const buttons = Array.from(document.querySelectorAll('button, input[type=submit], input[type=button], [role=button]')).map(el => ({
    tag: el.tagName.toLowerCase(),
    type: (el.getAttribute('type') || 'button').toLowerCase(),
    id: el.id || '',
    name: el.getAttribute('name') || '',
    text: norm(el.innerText || el.textContent || el.value),
    selector: selectorFor(el),
  })).filter(b => b.text || b.id || b.name);

  const forms = Array.from(document.querySelectorAll('form')).map((f, i) => ({
    index: i,
    id: f.id || '',
    name: f.getAttribute('name') || '',
    action: f.getAttribute('action') || '',
    method: (f.getAttribute('method') || 'get').toLowerCase(),
    selector: f.id ? `form#${cssEscape(f.id)}` : `form:nth-of-type(${i+1})`,
  }));

  return {
    url: location.href,
    title: document.title,
    forms,
    buttons,
    fields,
  };
}
"""


def inspect_form(url: str, headless: bool = True, timeout_ms: int = 30000) -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        # wait for JS-rendered forms (SPAs like Ashby/Greenhouse/Lever)
        try:
            page.wait_for_selector("input, textarea, select, button[type='submit']", timeout=8000)
        except Exception:
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass
        page.wait_for_timeout(800)
        data = page.evaluate(INSPECT_JS)
        # also capture a bit of frame info
        data["frames"] = [{"name": f.name, "url": f.url} for f in page.frames]
        browser.close()
    return data
