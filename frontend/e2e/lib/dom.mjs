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