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
 *  6. the ten grid dialog sites the first pass missed - the fullscreen/clear/
 *     item/position_selected dialogs of view-schedule, view-timeline,
 *     make-booking-timeline, edit-schedule and edit-schedule-timeline, each
 *     driven inside the VISIBLE component after its rows have rendered
 *  7. expired overlay                   - role=alertdialog + aria-label; it is
 *     a plain div, NOT an appDialog, so no Escape/focus-trap expectations.
 *  8. backups restore confirm           - the 15th instantiation: not reachable
 *     on the fixture, guarded + delegated to the directive unit spec
 *  9. the directive inventory itself, so a new dialog cannot silently escape
 *     this suite (source check).
 *
 * Coverage rule (11 §A): EVERY site instantiating the appDialog directive owes
 * the same contract, asserted by lib/dialog.mjs in all of them - the directive
 * is shared, so a site that skips it is a contract regression, not a coverage
 * choice.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ADMIN } from '../lib/framework.mjs';
import { FE_ROOT } from '../lib/config.mjs';
import { assertDialogContract, anyDialogOpen, DIALOG_SEL } from '../lib/dialog.mjs';
import {
  buttonStates,
  clickItemContent,
  mouseClickButton,
  mouseClickEmptySlot,
  waitForGridRows,
} from '../lib/dom.mjs';

/**
 * Directive instantiations to expect per template (bare `appDialog` attribute
 * or `[appDialog]` binding - NOT the `(appDialogEscape)` / `[appDialogLabel]`
 * input lines). Measured from source: 15 usages across 8 templates.
 */
const DIALOG_INVENTORY = {
  'src/app/runsheets/view-runsheet/groups/groups.component.html': 1,
  'src/app/scheduling/edit-schedule-timeline/edit-schedule-timeline.component.html': 3,
  'src/app/scheduling/edit-schedule/edit-schedule.component.html': 3,
  'src/app/scheduling/make-booking-timeline/make-booking-timeline.component.html': 2,
  'src/app/scheduling/make-booking/make-booking.component.html': 2,
  'src/app/scheduling/view-schedule/view-schedule.component.html': 2,
  'src/app/scheduling/view-timeline/view-timeline.component.html': 1,
  'src/app/shared/backups/backups.component.html': 1,
};

/**
 * The grid dialog sites beyond the five below, from the source inventory:
 * [name, route, visible tag, opener].
 *
 * Routes follow the master's own vocabulary - switchViewMode() maps the URL's
 * case segment onto view_mode via ['view','add','edit'] (scheduling-master
 * component), and both masters share it, so the timeline booking grid lives at
 * /schedules/timeline/add/. and its edit grid at /schedules/timeline/edit/.
 *
 * The openers live in dom.mjs so that every one of them is scoped to the
 * VISIBLE component and driven like a user (real mouse events, so the
 * directive's focus restoration onto the opener is actually exercised).
 * make-booking(-timeline) has no clear dialog and view-* none either: the
 * clear-confirm only exists in the two edit grids (@if(!disabled)).
 */
const GRID_SITES = [
  ['view-schedule fullscreen', '/schedules/schedule/.', 'app-view-schedule', 'fullscreen'],
  ['view-timeline fullscreen', '/schedules/timeline/.', 'app-view-timeline', 'fullscreen'],
  ['make-booking-timeline fullscreen', '/schedules/timeline/add/.', 'app-make-booking-timeline', 'fullscreen'],
  ['make-booking-timeline position_selected', '/schedules/timeline/add/.', 'app-make-booking-timeline', 'slot'],
  ['edit-schedule fullscreen', '/schedules/schedule/edit/.', 'app-edit-schedule', 'fullscreen'],
  ['edit-schedule clear', '/schedules/schedule/edit/.', 'app-edit-schedule', 'clear'],
  ['edit-schedule item', '/schedules/schedule/edit/.', 'app-edit-schedule', 'item'],
  ['edit-schedule-timeline fullscreen', '/schedules/timeline/edit/.', 'app-edit-schedule-timeline', 'fullscreen'],
  ['edit-schedule-timeline clear', '/schedules/timeline/edit/.', 'app-edit-schedule-timeline', 'clear'],
  ['edit-schedule-timeline item', '/schedules/timeline/edit/.', 'app-edit-schedule-timeline', 'item'],
];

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

    // --- 6. the remaining grid dialog sites (see GRID_SITES above) ------------------
    //
    // Each site is visited, its rows awaited, and the dialog driven inside the
    // VISIBLE component. Two live-run findings shaped this:
    //  - the masters keep all three grids mounted and hide the inactive ones with
    //    [hidden], so an unscoped selector drives a hidden copy;
    //  - focus is a condition, not a snapshot: the directive defers the CDK
    //    trap's initial focus, so a probe that clicked view-timeline's expand
    //    button immediately after navigation reported a correct dialog as
    //    "focus moved outside" (same site, rows awaited: focused in <1 ms).
    //    lib/dialog.mjs therefore polls for it with a bounded budget.
    for (const [name, route, tag, kind] of GRID_SITES) {
      await runner.visit(route, { selector: `${tag}:not([hidden])` });
      try {
        await waitForGridRows(page, tag);
        await assertDialogContract(runner, name, async () => {
          // RETURN the opener handle for the toolbar sites: a real mouse click
          // is what puts focus on the button before the trap activates, and
          // that button is what the contract must find focused again after
          // Escape (dropping the return silently degrades the target to `body`
          // - the first run of this block failed exactly that way).
          if (kind === 'fullscreen') return mouseClickButton(page, tag, { index: 0 });
          if (kind === 'clear') return mouseClickButton(page, tag, { icon: 'calendar-xmark' });
          if (kind === 'slot') return mouseClickEmptySlot(page, tag); // non-focusable div: #main is the target
          return clickItemContent(page, tag); // programmatic click on .time-sch-item-content
        });
      } catch (err) {
        // A site that cannot even be driven must show up as a failed check, not
        // as a missing line in the report.
        await runner.check(`${name}: dialog opens`, false, String(err?.message ?? err).slice(0, 200));
      }
    }

    // --- 7. expired overlay: alertdialog contract (plain div, not an appDialog) -----------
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

    // --- 8. backups restore confirmation: guarded, not driven -------------------------
    //
    // The 15th instantiation (src/app/shared/backups/backups.component.html).
    // Both restore triggers render [disabled] on this fixture because no backup
    // archive exists (disable_int_restore() / disable_ext_restore()), and the
    // suite must not manufacture one: a backup/restore cycle rewrites the whole
    // database and would invalidate every other suite's DB proofs. So the page
    // is asserted reachable and correctly disabled here, while the dialog's own
    // behaviour stays covered by the directive's unit spec
    // (src/app/ui/dialog/dialog.directive.spec.ts, karma).
    await runner.visit('/profile-backups/.', { selector: 'app-shared-backups' });
    await runner.check('backups restore confirm: triggers render disabled (not drivable on the fixture)', async () => {
      const restore = (await buttonStates(page, 'app-shared-backups')).filter((b) => b.icon === 'arrow-rotate-left');
      runner.note('dialogs.backupsRestoreButtons', JSON.stringify(restore));
      return restore.length >= 1 && restore.every((b) => b.disabled);
    });

    // --- 9. the denominator: no dialog may leave this suite unnoticed ------------------
    //
    // The suite's claim is "every dialog site", so the number of sites is
    // pinned to the source instead of to the suite's own list: a new modal
    // built with the directive makes this check fail until it is added above.
    await runner.check('appDialog inventory: 15 directive instantiations in 8 templates', () => {
      const use = /\[appDialog\]|\sappDialog(?![A-Za-z])/g; // bare attribute or [appDialog] binding
      let total = 0;
      const drift = [];
      for (const [file, want] of Object.entries(DIALOG_INVENTORY)) {
        const got = (readFileSync(join(FE_ROOT, file), 'utf8').match(use) ?? []).length;
        total += got;
        if (got !== want) drift.push(`${file}=${got} want ${want}`);
      }
      return {
        ok: total === 15 && drift.length === 0,
        detail: drift.length ? `drift: ${drift.join(' ')}` : `total=15 across ${Object.keys(DIALOG_INVENTORY).length} templates`,
      };
    });

    runner.note('dialogs.anyOpenAtEnd', await anyDialogOpen(page));
  },
};