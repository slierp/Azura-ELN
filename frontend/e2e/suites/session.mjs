/**
 * Suite: session (§D8) - the real cookie lifecycle against the throwaway
 * backend: login sets the session cookies, the chip reflects them, the
 * countdown ticks, logout clears every cookie but the auto-login one, and a
 * cookieless load ends at the expired overlay / portal redirect.
 *
 * THE ONE SLOW CHECK: the countdown label has minute granularity and the chip
 * ticks every 30 s (TICK_MS), so proving it decrements takes up to ~90 s.
 * It is deliberately compressed by first forcing the cached expiration to
 * now+4 min, which simultaneously proves the chip's `danger` state (< 5 min).
 */
import { ADMIN } from '../lib/framework.mjs';

const CHIP_LABEL_RE = /^\d{2}:\d{2}$/;

export default {
  name: 'session',

  async run(runner) {
    const { page } = runner;
    const api = runner.opts.api;

    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    // --- cookies after login ---------------------------------------------------------
    await runner.check('login set the session cookies (expiration present)', async () => {
      const cookies = await page.cookies(api);
      const names = cookies.map((c) => c.name);
      runner.note('session.cookiesAfterLogin', names.join(','));
      return names.includes('expiration') && cookies.length >= 2;
    });

    // --- chip on a fresh load ----------------------------------------------------------
    await runner.visit('/', { selector: 'app-main' });
    await runner.check('session chip: rendered with a state and an HH:MM label', () =>
      page.evaluate((reSrc) => {
        const chip = document.querySelector('.session-chip');
        if (!chip) return false;
        const state = chip.getAttribute('data-state');
        const label = chip.querySelector('.session-chip-label')?.textContent?.trim() ?? '';
        return !!state && state !== 'none' && new RegExp(reSrc).test(label);
      }, CHIP_LABEL_RE.source),
    );

    await runner.check('live backend: no static-demo banner on home', async () =>
      !(await runner.bodyText()).includes('Demo version with static content'),
    );

    // --- force a near expiration: danger state + ticking countdown ----------------------
    await runner.check('chip flips to data-state=danger under 5 minutes', async () => {
      await page.evaluate(() => {
        // readExpirationDate() prefers the localStorage cache; forcing it is
        // the documented way to test the countdown without waiting for the real
        // session to age (the cookie itself stays valid - logout proof below)
        localStorage.setItem('expiration', new Date(Date.now() + 4 * 60 * 1000).toISOString());
      });
      await runner.gotoFE('/');
      await page.waitForSelector('.session-chip', { timeout: 15_000 });
      return page
        .waitForFunction(
          () => document.querySelector('.session-chip')?.getAttribute('data-state') === 'danger',
          { timeout: 15_000 },
        )
        .then(() => true);
    });

    await runner.check('countdown label decrements (minute granularity, <= ~90 s)', async () => {
      const before = await page.evaluate(
        () => document.querySelector('.session-chip-label')?.textContent?.trim() ?? '',
      );
      const t0 = Date.now();
      await page.waitForFunction(
        (prev) => (document.querySelector('.session-chip-label')?.textContent?.trim() ?? '') !== prev,
        { timeout: 100_000 },
        before,
      );
      runner.note('session.countdownDecrementMs', Date.now() - t0);
      return true;
    }, '', 130_000); // per-check budget: the global 45 s check-timeout killed
    // this proof in the first live run - a minute-granularity label can take
    // ~90 s to visibly decrement (30 s tick + minute boundary).

    // --- §D7: force an EXPIRED cookie via CDP setCookie -> alertdialog, no console errors --
    await runner.check('expired cookie (CDP setCookie): role=alertdialog overlay, zero console errors', async () => {
      const errorsBefore = runner.noise.console.filter(
        (n) => n.type === 'error' || n.type === 'pageerror',
      ).length;
      await page.evaluate(() => localStorage.removeItem('expiration')); // the cache outranks the cookie
      // a past value in the app's own wire format: getCookie() returns it verbatim
      // (unquoted), readExpirationDate() appends 'Z' -> valid past UTC -> expireSession()
      await page.setCookie({ name: 'expiration', value: '2020-01-01T00:00:00', url: api });
      await runner.gotoFE('/');
      await page.waitForSelector('.expired-dialog', { timeout: 20_000 });
      const overlayOk = await page.evaluate(() => {
        const el = document.querySelector('.expired-dialog');
        return el?.getAttribute('role') === 'alertdialog' && (el.getAttribute('aria-label') ?? '').length > 0;
      });
      const newErrors = runner.noise.console
        .filter((n) => n.type === 'error' || n.type === 'pageerror')
        .slice(errorsBefore);
      runner.note('session.consoleErrorsDuringExpiry', newErrors.length);
      return overlayOk && newErrors.length === 0;
    });

    // --- logout clears every cookie but the auto-login one -------------------------------
    await runner.check('logout clears all session cookies (auto-login excepted)', async () => {
      await page.goto(`${api}/healthz`, { waitUntil: 'domcontentloaded', timeout: 15_000 }).catch(() => {});
      const status = await page.evaluate(async () => {
        const r = await fetch('/api/logout', { method: 'POST', credentials: 'include' });
        return r.status;
      });
      if (status >= 400) return false;
      const cookies = await page.cookies(api);
      return cookies.every(
        (c) => c.name === 'http-only-insecure-auto-login' || !c.value || c.value === 'deleted',
      );
    });

    // --- cookieless load ends at the expired overlay / portal -----------------------------
    await runner.check('cookieless load: expired overlay or portal redirect (no app shell)', async () => {
      await runner.gotoFE('/');
      await page.evaluate(() => localStorage.removeItem('expiration'));
      await runner.gotoFE('/');
      const deadline = Date.now() + 15_000;
      while (Date.now() < deadline) {
        const state = await page.evaluate(() => ({
          overlay: !!document.querySelector('.expired-dialog'),
          portal: location.pathname.startsWith('/portal'),
        }));
        if (state.overlay || state.portal) return true;
        // eslint-disable-next-line no-await-in-loop
        await new Promise((r) => setTimeout(r, 500));
      }
      return false;
    });
  },
};