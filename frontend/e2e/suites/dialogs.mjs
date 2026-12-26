/**
 * Suite: dialogs (§D6) - the B16 dialog contract asserted live at every
 * distinct dialog site, plus the module-level stack behaviour and the
 * expired-session alertdialog.
 *
 * Sites (prompt 11 §A) - 1..3 run on `/schedules/schedule/add/.`: the booking
 * grid lives inside scheduling-master behind view_mode==1 and the `:id` deep
 * link drives it via handleNavigation() (create-schedule renders
 * app-create-schedule, which is why the first live run crashed here).
 *  1. make-booking fullscreen overlay   - class-toggle appDialog
 *  2. make-booking position_selected    - @if appDialog (opened by a real
 *     mouse click on the TOOLA gantt row -> clickSelect)
 *  3. stack: 1 + 2 open at once         - Escape closes ONLY the topmost
 *  4. view-schedule resource_selected   - @if appDialog via td#row_td click
 *  5. view-sheet groups delete confirm  - @if appDialog; Escape must cancel
 *     (group count unchanged in the DB afterwards)
 *  6. expired overlay                   - role=alertdialog + aria-label; it is
 *     a plain div, NOT an appDialog, so no Escape/focus-trap expectations.
 */
import { ADMIN } from '../lib/framework.mjs';
import { assertDialogContract, anyDialogOpen, DIALOG_SEL } from '../lib/dialog.mjs';

/** Mouse-click the TOOLA gantt row's container; `scope` restricts to a subtree. */
async function clickToolaRow(page, scope = '') {
  const box = await page.evaluate((s) => {
    const root = s ? document.querySelector(s) : document;
    if (!root) return null;
    const rows = [...root.querySelectorAll('tbody tr')];
    // Containers must be scoped to the row's OWN table wrapper: hidden CDK
    // overlay grid copies put unrelated .time-sch-section-container divs in
    // the document (measured: 18 document-wide vs 6 inside app-make-booking),
    // so document-wide index matching lands on a 0x0 hidden element. Iterate
    // VISIBLE-FIRST (run #3: the first TOOLA row match can be a hidden copy,
    // whose container has no size -> crash with "no TOOLA container").
    for (const row of rows) {
      if (!row.querySelector('td.time-sch-section')?.textContent.includes('TOOLA')) continue;
      const table = row.closest('table');
      const wrap = table?.parentElement.querySelector(':scope > .time-sch-section-wrapper');
      const conts = wrap ? [...wrap.querySelectorAll('.time-sch-section-container')] : [];
      const idx = [...table.querySelectorAll('tbody tr')].indexOf(row);
      const cont = conts[idx];
      if (!cont) continue;
      const r = cont.getBoundingClientRect();
      if (!r.width || !r.height) continue; // hidden CDK overlay copy
      // Click an EMPTY slot: clicking an existing .time-sch-item fires
      // ignoreClickSelect (make-booking.component.html), which sets ignore_click
      // and SUPPRESSES the next clickSelect - so the position_selected dialog
      // never opens (run #4: seeded items sat under the old fixed 40% point).
      // Scan the item left/width percentages for an unoccupied slot.
      const occupied = [...cont.querySelectorAll('.time-sch-item')].map((i) => {
        const l = parseFloat(i.style.left) || 0;
        return [l, l + (parseFloat(i.style.width) || 0)];
      });
      let pct = null;
      for (let p = 5; p <= 95; p += 5) {
        if (!occupied.some(([l, rr]) => p >= l - 3 && p <= rr + 3)) { pct = p; break; }
      }
      if (pct === null) continue; // fully occupied row - try the next TOOLA row
      return { x: r.left + (r.width * pct) / 100, y: r.top + r.height / 2 };
    }
    return null;
  }, scope);
  if (!box) throw new Error(`no visible TOOLA container in scope '${scope}'`);
  await page.mouse.click(box.x, box.y);
}

export default {
  name: 'dialogs',

  async run(runner) {
    const { page } = runner;
    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    // --- 1. make-booking fullscreen (class-toggle appDialog) --------------------------
    await runner.visit('/schedules/schedule/add/.', { selector: 'app-make-booking:not([hidden])' });
    await page.waitForFunction(
      () => document.querySelectorAll('app-make-booking .time-sch-section').length >= 4,
      { timeout: 20_000 },
    );
    await assertDialogContract(
      runner,
      'make-booking fullscreen',
      async () => {
        // real mouse click: the contract restores focus to the opener, so the
        // opener must actually receive focus (el.click() would not). Return
        // the button handle - a real click focuses it, so the pre-click
        // activeElement (body) is NOT the restoration target.
        const handle = await page.evaluateHandle(
          () => document.querySelector('app-make-booking .buttons.is-centered button'), // expand
        );
        const box = await page.evaluate(
          (el) => {
            const r = el.getBoundingClientRect();
            return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
          },
          handle,
        );
        await page.mouse.click(box.x, box.y);
        return handle;
      },
    );

    // --- 2. position_selected (@if appDialog) ------------------------------------------
    await assertDialogContract(
      runner,
      'make-booking position_selected',
      () => clickToolaRow(page),
    );

    // --- 3. stack: Escape closes only the topmost ----------------------------------------
    await runner.check('dialog stack: Escape closes only the topmost dialog', async () => {
      // reopen fullscreen (#1)
      const box = await page.evaluate(() => {
        const b = document.querySelector('app-make-booking .buttons.is-centered button');
        const r = b.getBoundingClientRect();
        return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
      });
      await page.mouse.click(box.x, box.y);
      await page.waitForFunction((sel) => !!document.querySelector(sel), { timeout: 8000 }, DIALOG_SEL);

      // open position_selected (#2) from INSIDE the fullscreen grid
      await clickToolaRow(page, '.modal-content');
      await page.waitForFunction(
        () => document.querySelectorAll('[role="dialog"][aria-modal="true"]').length >= 2,
        { timeout: 8000 },
      );

      // first Escape: #2 closes, #1 stays
      await page.keyboard.press('Escape');
      await page.waitForFunction(
        () => document.querySelectorAll('[role="dialog"][aria-modal="true"]').length === 1,
        { timeout: 8000 },
      );
      const stillFullscreen = await page.evaluate(
        () => !!document.querySelector('app-make-booking .modal.is-active'),
      );

      // second Escape: #1 closes
      await page.keyboard.press('Escape');
      await page.waitForFunction(
        () => document.querySelectorAll('[role="dialog"][aria-modal="true"]').length === 0,
        { timeout: 8000 },
      );
      return stillFullscreen;
    });

    // --- 4. view-schedule resource_selected ----------------------------------------------
    await runner.visit('/schedules/schedule/.', { selector: 'app-scheduling-master' });
    await page.waitForSelector('app-view-schedule', { timeout: 25_000 });
    await page.waitForFunction(
      () => document.querySelectorAll('app-view-schedule .time-sch-section').length >= 4,
      { timeout: 20_000 },
    );
    await assertDialogContract(
      runner,
      'view-schedule resource_selected',
      async () => {
        // td#row_td is the resource label cell - left of the item overlay, so a
        // real click there always reaches showResource() (TOOLA has fixture items)
        const box = await page.evaluate(() => {
          const tds = [...document.querySelectorAll('app-view-schedule td#row_td')];
          const td = tds.find((t) => t.textContent.includes('TOOLA'));
          if (!td) return null;
          const r = td.getBoundingClientRect();
          return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        });
        if (!box) throw new Error('no TOOLA td#row_td');
        await page.mouse.click(box.x, box.y);
      },
    );

    // --- 5. view-sheet groups delete confirm (Escape must cancel) -------------------------
    await runner.visit('/experiments/sheet/1001/.', { selector: 'app-view-runsheet' });
    await page.waitForSelector('app-groups button', { timeout: 20_000 });
    const groupsBefore = runner.dbCount('runsheets_group');
    await assertDialogContract(
      runner,
      'view-sheet group delete confirm',
      async () => {
        await page.evaluate(() => document.querySelector('app-groups .buttons button').click()); // pen-ruler
        await page.waitForSelector('app-groups input[formcontrolname="label"]', { timeout: 10_000 });
        await page.evaluate(() => {
          const row = document.querySelector('app-groups tr');
          row.querySelector('button')?.click(); // trash -> askConfirmDelete
        });
      },
    );
    await runner.check('dialogs: Escape cancelled the delete (group count unchanged in DB)', () =>
      runner.dbCount('runsheets_group') === groupsBefore,
    );

    // --- 6. expired overlay: alertdialog contract (plain div, not an appDialog) -----------
    await runner.check('expired overlay: role=alertdialog + accessible name + live countdown', async () => {
      // force expiry BOTH ways: readExpirationDate() prefers the localStorage
      // cache, so the cookie alone would not trigger the overlay (the cookie is
      // set too, mirroring what the countdown service writes on forced logout)
      await runner.visit('/', { selector: 'app-main' });
      await page.evaluate(() => {
        localStorage.setItem('expiration', '2020-01-01T00:00:00.000Z');
      });
      await runner.gotoFE('/');
      await page.waitForSelector('.expired-dialog', { timeout: 15_000 });
      return page.evaluate(() => {
        const el = document.querySelector('.expired-dialog');
        const name = (el.getAttribute('aria-label') ?? '').trim();
        // NOTE: this overlay is a plain div, not an appDialog - it carries
        // role=alertdialog + aria-label but no aria-modal/tabindex/focus-trap,
        // so those appDialog fields are deliberately not asserted here.
        return {
          ok:
            el.getAttribute('role') === 'alertdialog' &&
            name.length > 0 &&
            !!el.querySelector('[aria-live="polite"]') &&
            !!el.querySelector('a.expired-portal'),
          detail: `role=${el.getAttribute('role')} name='${name}'`,
        };
      });
    });
    await runner.check('expired overlay: no appDialog role=dialog leaked onto the page', () =>
      page.evaluate((sel) => !document.querySelector(`${sel}:not([role="alertdialog"])`), DIALOG_SEL),
    );

    runner.note('dialogs.anyOpenAtEnd', await anyDialogOpen(page));
  },
};