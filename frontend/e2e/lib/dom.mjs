/**
 * Shared DOM helpers for the live suites (prompt 12 §D).
 *
 * Everything here is a *conditional* wait or a precise interaction - a bare
 * sleep only ever lives inside lib/framework.mjs wait helpers. The suites stay
 * declarative: visit -> wait-for-condition -> assert.
 */
import { readFileSync } from 'node:fs';

/** Conditional wait: every substring present in document.body.innerText. */
export async function waitForText(page, subs, { timeoutMs = 15_000 } = {}) {
  await page.waitForFunction(
    (needed) => {
      const t = document.body?.innerText ?? '';
      return needed.every((s) => t.includes(s));
    },
    { timeout: timeoutMs },
    subs,
  );
}

/**
 * Negative assertion: none of the substrings may be present *right now*.
 * Call it only after the page settled on its positive counterpart - a
 * negative checked before async data lands is not a proof (the prompt-11
 * probe's `text.length>50` style checks passed on error pages; these do not).
 */
export async function textAbsent(page, subs) {
  const t = await page.evaluate(() => document.body?.innerText ?? '');
  const found = subs.filter((s) => t.includes(s));
  return { ok: found.length === 0, detail: found.length ? `found: ${found.join(',')}` : '' };
}

/** Click the button at `buttonIndex` inside the first row/tr/column containing `rowText`. */
export function clickRowButton(page, rowText, buttonIndex = 0) {
  return page.evaluate(
    ([text, idx]) => {
      const rows = [...document.querySelectorAll('tr, .column')];
      const row = rows.find((r) => r.textContent.includes(text));
      if (!row) return `no row containing '${text}'`;
      const buttons = row.querySelectorAll('button');
      if (!buttons[idx]) return `row has only ${buttons.length} button(s), wanted index ${idx}`;
      buttons[idx].click();
      return true;
    },
    [rowText, buttonIndex],
  ).then((r) => (r === true ? true : Promise.reject(new Error(String(r)))));
}

/**
 * Real mouse click on the element matching `selector` (focus lands on it -
 * the dialog contract restores focus to the opener, so the opener must be a
 * focused element, which programmatic el.click() does not guarantee).
 */
export async function mouseClick(page, selector) {
  const box = await page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width && r.height ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null;
  }, selector);
  if (!box) throw new Error(`mouseClick: no visible element for ${selector}`);
  await page.mouse.click(box.x, box.y);
}

/** The n-th (0-based) button inside the first container matching `containerSel`. */
export function toolbarButtons(page, containerSel) {
  return page.evaluate((sel) => {
    const c = document.querySelector(sel);
    return c ? [...c.querySelectorAll('button')].length : 0;
  }, containerSel);
}

/** Click the n-th (0-based) button inside the first container matching `containerSel`. */
export async function clickToolbarButton(page, containerSel, index) {
  const box = await page.evaluate(
    ([sel, idx]) => {
      const c = document.querySelector(sel);
      const b = c && c.querySelectorAll('button')[idx];
      if (!b) return null;
      const r = b.getBoundingClientRect();
      return r.width && r.height ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null;
    },
    [containerSel, index],
  );
  if (!box) throw new Error(`clickToolbarButton: no button ${index} in ${containerSel}`);
  await page.mouse.click(box.x, box.y);
}

/** Parse an XLIFF catalog and return the translated target for `source` (i18n suite). */
export function xliffTarget(xlfPath, source) {
  const xml = readFileSync(xlfPath, 'utf8');
  const units = xml.match(/<trans-unit[\s\S]*?<\/trans-unit>/g) ?? [];
  for (const u of units) {
    const s = u.match(/<source[^>]*>([\s\S]*?)<\/source>/);
    const t = u.match(/<target[^>]*>([\s\S]*?)<\/target>/);
    if (s && t && s[1].trim() === source) return t[1].trim();
  }
  return null;
}

// ----------------------------------------------------------------------------------
// Scheduling-grid helpers, SCOPED TO THE VISIBLE COMPONENT (dialogs / write suites).
//
// The scheduling and timeline masters always mount all three children (view /
// make-booking / edit-schedule) and switch between them with `[hidden]`, so every
// selector must be scoped with `:not([hidden])` - an unscoped query drives a hidden
// copy. Rows and their item overlays additionally live in the row's OWN table
// wrapper (.time-sch-content-wrap > table + .time-sch-section-wrapper): hidden CDK
// overlay copies put unrelated 0x0 containers in the document, so lookups go
// row -> table -> wrapper -> container[index-of-row] and skip containers with no
// size. (Both traps are documented in suites/dialogs.mjs clickToolaRow and prompts/12-live-backend-e2e-notes.md §7.1.)
// ----------------------------------------------------------------------------------

/** True once the visible component has rendered its gantt rows. */
export async function waitForGridRows(page, tag, { timeoutMs = 25_000 } = {}) {
  await page.waitForFunction(
    ([t]) => {
      const root = document.querySelector(`${t}:not([hidden])`);
      if (!root) return false;
      return [...root.querySelectorAll('tbody tr')].filter((tr) =>
        tr.querySelector('td.time-sch-section'),
      ).length >= 1;
    },
    { timeout: timeoutMs },
    [tag],
  );
}

/**
 * Real mouse click on a button inside the VISIBLE component. `index` picks the
 * n-th button of the container matching `containerSel` (default the shared
 * `.buttons.is-centered` toolbar); `icon` picks instead the button carrying that
 * fa-icon. Returns the ElementHandle so the dialog contract can assert focus
 * restoration on the element the user actually clicked.
 */
export async function mouseClickButton(
  page,
  tag,
  { index = 0, containerSel = '.buttons.is-centered', icon = null } = {},
) {
  const handle = await page.evaluateHandle(
    ([t, sel, i, ic]) => {
      const root = document.querySelector(`${t}:not([hidden])`);
      if (!root) throw new Error(`no visible ${t}`);
      let btn = null;
      for (const g of [...root.querySelectorAll(sel)]) {
        if (ic) {
          btn = [...g.querySelectorAll('button')].find((b) => b.querySelector(`fa-icon[icon="${ic}"]`));
        } else {
          btn = g.querySelectorAll('button')[i] ?? null;
        }
        if (btn) break;
      }
      if (!btn) throw new Error(`no button found for ${t} ${sel} ${ic ?? i}`);
      return btn;
    },
    [tag, containerSel, index, icon],
  );
  const box = await page.evaluate((el) => {
    const r = el.getBoundingClientRect();
    return r.width && r.height ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null;
  }, handle);
  if (!box) {
    await handle.dispose();
    throw new Error(`mouseClickButton: ${tag} button has no visible box`);
  }
  await page.mouse.click(box.x, box.y);
  return handle;
}

/** Real mouse click on an EMPTY slot of the first sized container of `tag`. */
export async function mouseClickEmptySlot(page, tag) {
  const pt = await page.evaluate((t) => {
    const root = document.querySelector(`${t}:not([hidden])`);
    if (!root) return null;
    for (const row of root.querySelectorAll('tbody tr')) {
      const table = row.closest('table');
      if (!table) continue;
      const wrap = table.parentElement?.querySelector(':scope > .time-sch-section-wrapper');
      if (!wrap) continue;
      const cont = wrap.querySelectorAll('.time-sch-section-container')[
        [...table.querySelectorAll('tbody tr')].indexOf(row)
      ];
      if (!cont) continue;
      const rect = cont.getBoundingClientRect();
      if (!rect.width || !rect.height) continue; // hidden CDK overlay copy
      const occupied = [...cont.querySelectorAll('.time-sch-item')].map((i) => {
        const l = parseFloat(i.style.left) || 0;
        return [l, l + (parseFloat(i.style.width) || 0)];
      });
      for (let p = 5; p <= 95; p += 5) {
        if (!occupied.some(([l, r]) => p >= l - 3 && p <= r + 3)) {
          return { x: rect.left + (rect.width * p) / 100, y: rect.top + rect.height / 2 };
        }
      }
    }
    return null;
  }, tag);
  if (!pt) throw new Error(`mouseClickEmptySlot: no free slot in ${tag}`);
  await page.mouse.click(pt.x, pt.y);
}

/** Programmatic click on the first `.time-sch-item-content` of a sized row of `tag`. */
export async function clickItemContent(page, tag) {
  const done = await page.evaluate((t) => {
    const root = document.querySelector(`${t}:not([hidden])`);
    if (!root) return false;
    for (const row of root.querySelectorAll('tbody tr')) {
      const table = row.closest('table');
      if (!table) continue;
      const wrap = table.parentElement?.querySelector(':scope > .time-sch-section-wrapper');
      if (!wrap) continue;
      const cont = wrap.querySelectorAll('.time-sch-section-container')[
        [...table.querySelectorAll('tbody tr')].indexOf(row)
      ];
      if (!cont) continue;
      const rect = cont.getBoundingClientRect();
      if (!rect.width || !rect.height) continue; // hidden CDK overlay copy
      // The edit handler sits on .time-sch-item-content, NOT on the outer
      // .time-sch-item (blocked items carry no content div at all).
      const item = cont.querySelector('.time-sch-item .time-sch-item-content');
      if (!item) continue;
      item.click();
      return true;
    }
    return false;
  }, tag);
  if (!done) throw new Error(`clickItemContent: no clickable item in ${tag}`);
}

/** Button states (fa-icon name + disabled) inside a selector, for guard checks. */
export function buttonStates(page, scopeSel) {
  return page.evaluate((sel) => {
    const root = document.querySelector(sel);
    if (!root) return [];
    return [...root.querySelectorAll('button')].map((b) => ({
      icon: b.querySelector('fa-icon')?.getAttribute('icon') ?? null,
      disabled: b.hasAttribute('disabled'),
    }));
  }, scopeSel);
}
