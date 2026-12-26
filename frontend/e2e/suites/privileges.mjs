/**
 * Suite: privileges (§D7) - the same UI action must be DENIED for the plain
 * fixture user and ACCEPTED for the admin, against the real backend.
 *
 * Backend contract: writes are gated by `check_authentication_staff` (plain
 * user => 403), reads are open to any authenticated user. The 403s this
 * suite deliberately provokes are the only entries on the expected-noise
 * allow-list (^403 .*\/api\/).
 *
 * Client-side half (run #2 lesson): the equipment add button is [disabled]
 * for a plain user (`!session.canEdit()`), so the UI never fires the denied
 * POST - the suite proves the gate AND the backend 403 separately.
 */
import { ADMIN, USER } from '../lib/framework.mjs';
import { sleep, API } from '../lib/config.mjs';
import { waitForText } from '../lib/dom.mjs';

const ADD_ROW_INPUT = 'table input[formcontrolname="name"]';
const ADD_ROW_BUTTON = 'table tbody tr:has(input[formcontrolname="name"]) button';

export default {
  name: 'privileges',

  async run(runner) {
    const { page } = runner;

    // --- plain user: reads allowed, writes denied -------------------------------------
    await runner.check('login plain user returns 200', async () => (await runner.loginAs(page, USER)) === 200);

    await runner.check('plain user: profile-administration lists NO user data (named negative)', async () => {
      await runner.visit('/profile-administration/.', { selector: 'app-profile-administration' });
      const text = await runner.bodyText();
      // the requirement is "must not see profile-administration data" - a 403 body,
      // an empty list or an access-denied state all satisfy it; usernames never do
      return !text.includes('FEPA') && !text.includes('FEUB');
    });

    await runner.check('plain user: shell chrome still renders (nav visible, no crash)', async () => {
      const navVisible = await page.evaluate(() => {
        const nav = document.querySelector('nav.side-nav');
        return !!nav && getComputedStyle(nav).display !== 'none';
      });
      // KNOWN GAP (note, not a failure): the 'Profile administration' nav entry is
      // rendered for EVERY user - NavItem.privilege exists but no shortcut carries
      // one (nav.service.ts:54-58 "reserved for prompt 06"). Access control is
      // enforced server-side (403), which the checks above and below prove.
      runner.note(
        'privileges.navGatingGap',
        'NavItem.privilege is never populated - admin-only nav entries are visible to ' +
          'plain users and denied by the backend 403 instead',
      );
      return navVisible && !(await page.$('app-error'));
    });

    await runner.check('plain user: no API call 500s (403s are the expected denials)', () => {
      // Suite-scoped on purpose: runner.noise.api is cumulative for the whole
      // sweep, and the deliberate duplicate create-tool 500 from write:resources
      // is allow-listed hygiene noise - this check only owns the privileges
      // phase (run #3 caught that foreign 500 and failed).
      const fives = runner.noise.api.filter((n) => n.suite === 'privileges' && n.status >= 500);
      return fives.length === 0;
    });

    await runner.check('plain user: equipment page is readable (TOOLA/TOOLB visible)', async () => {
      await runner.visit('/facilities/equipment/.', { selector: 'app-tools' });
      await waitForText(page, ['TOOLA', 'TOOLB']);
      return true;
    });

    const toolsBefore = runner.dbCount('resources_tool');
    // Run #2 proved the original premise wrong: a plain user's add button is
    // [disabled] (tools.component ngOnInit: !session.canEdit() -> disabled), so
    // the UI never fires the POST and no toast can appear. The contract has two
    // halves: the client-side gate, and the server-side 403 that makes the gate
    // a UX nicety rather than a security boundary (session.service.ts header:
    // "never a security boundary"). probe8 measured the 403; prove it live with
    // an in-page fetch carrying the real plain session.
    await runner.check('plain user: equipment add button is client-side disabled', async () => {
      const state = await page.evaluate(
        (sel) => {
          const b = document.querySelector(sel);
          return b ? b.hasAttribute('disabled') : null;
        },
        ADD_ROW_BUTTON,
      );
      runner.note('privileges.addButtonDown', String(state));
      return state === true;
    });

    await runner.check('plain user: backend still denies the write (403, DB unchanged)', async () => {
      const status = await page.evaluate(async (api) => {
        const r = await fetch(`${api}/api/create-tool`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ name: 'E2EPRIV' }),
        });
        return r.status;
      }, API);
      runner.note('privileges.plainWriteStatus', String(status));
      // a short settle window makes the "nothing landed" DB proof race-free
      await sleep(500);
      return (
        status === 403 &&
        runner.dbCount('resources_tool') === toolsBefore &&
        runner.dbCount('resources_tool', "name='E2EPRIV'") === 0
      );
    });

    // --- admin: the identical flow succeeds ----------------------------------------------
    await runner.check('login admin returns 200 (cookies replaced in this context)', async () =>
      (await runner.loginAs(page, ADMIN)) === 200,
    );

    await runner.check('admin: profile-administration lists FEPA + FEUB', async () => {
      await runner.visit('/profile-administration/.', { selector: 'app-profile-administration' });
      await waitForText(page, ['FEPA', 'FEUB']);
      return true;
    });

    await runner.check('admin: the identical write attempt succeeds (row + DB)', async () => {
      await runner.visit('/facilities/equipment/.', { selector: 'app-tools' });
      await waitForText(page, ['TOOLA']);
      await page.click(ADD_ROW_INPUT);
      await page.type(ADD_ROW_INPUT, 'E2EPRIV');
      await page.click(ADD_ROW_BUTTON);
      await waitForText(page, ['E2EPRIV']);
      return runner.dbCount('resources_tool', "name='E2EPRIV'") === 1;
    });

    // restore the baseline through the UI (pen -> ask -> confirm), proving the
    // delete path for admin as well and leaving the fixture untouched
    await runner.check('admin: E2EPRIV deleted again (baseline restored in DB)', async () => {
      await runner.page.evaluate(() => {
        const rows = [...document.querySelectorAll('tr, .column')];
        const row = rows.find((r) => r.textContent.includes('E2EPRIV'));
        row?.querySelectorAll('button')[0]?.click();
      });
      await page.waitForSelector('section.az-card input[formcontrolname="name"]', { timeout: 8000 });
      await page.click('section.az-card button.az-btn-primary'); // ask delete
      await page.waitForSelector('section.az-card button.az-btn-danger', { timeout: 8000 });
      await page.click('section.az-card button.az-btn-danger');
      await page.waitForFunction(() => !document.body.innerText.includes('E2EPRIV'), { timeout: 15_000 });
      return (
        runner.dbCount('resources_tool', "name='E2EPRIV'") === 0 &&
        runner.dbCount('resources_tool') === toolsBefore
      );
    });

    runner.note('privileges.403sObserved', runner.noise.api.filter((n) => n.status === 403).length);
  },
};