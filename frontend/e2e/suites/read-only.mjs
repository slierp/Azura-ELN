/**
 * Suite: read-only (§D1-§D4) - the route sweep, chrome contract, fixture
 * visibility and the quick-jump, all against the real throwaway backend.
 *
 * Every route is visited with a conditional wait on its component selector
 * (runner.visit), never a fixed sleep; fixture assertions wait for the seeded
 * text to land, then read document.body.innerText once.
 */
import { ADMIN } from '../lib/framework.mjs';
import { waitForText, textAbsent } from '../lib/dom.mjs';
import { SEEDED } from '../accounts.mjs';

/**
 * [path, component selector, label, expects app-page-shell chrome]
 * Exported so the §F prod-parity pass (e2e/prod-sweep.mjs) sweeps the SAME
 * route table against the built output instead of maintaining a copy.
 */
export const ROUTES = [
  ['/', 'app-main', 'home', false],
  ['/profile-settings/.', 'app-profile-settings', 'profile-settings', true],
  ['/profile-gallery/.', 'app-list-profiles', 'profile-gallery', true],
  ['/profile-administration/.', 'app-profile-administration', 'profile-administration', true],
  ['/global-settings/.', 'app-global-settings', 'global-settings', true],
  ['/user-guide/.', 'app-user-guide', 'user-guide', true],
  ['/data-reporting/.', 'app-data-reporting', 'data-reporting', true],
  ['/profile-backups/.', 'app-shared-backups', 'profile-backups', true],
  ['/messages/.', 'app-messages', 'messages', true],
  ['/facilities/facilities-overview/.', 'app-list-resources', 'facilities-overview', true],
  ['/facilities/categories-recipes/.', 'app-processes', 'categories-recipes', true],
  ['/facilities/materials/.', 'app-samples', 'materials', true],
  ['/facilities/equipment/.', 'app-tools', 'equipment', true],
  ['/facilities/operators/.', 'app-operators', 'operators', true],
  ['/facilities/qualifications/.', 'app-qualifications', 'qualifications', true],
  ['/facilities/backups/.', 'app-backups', 'facilities-backups', true],
  ['/experiments/sheets/.', 'app-list-runsheets', 'sheets-list', true],
  ['/experiments/new-sheet/.', 'app-new-runsheet', 'new-sheet', true],
  ['/experiments/sheet/1001/.', 'app-view-runsheet', 'view-sheet', true],
  ['/experiments/backups/.', 'app-backups', 'experiments-backups', true],
  ['/schedules/create-schedule/.', 'app-create-schedule', 'create-schedule', true],
  ['/schedules/automated-updates/.', 'app-automatic-update', 'automated-updates', true],
  ['/schedules/schedule/.', 'app-scheduling-master', 'schedule', true],
  ['/schedules/timeline/.', 'app-timeline-master', 'timeline', true],
  ['/schedules/event-log/.', 'app-eventlog', 'event-log', true],
  ['/bogus-route/xyz', 'app-error', 'wildcard-error', false],
];

/** Fixture text that must be visible on the given route label. */
const FIXTURE_TEXT = {
  equipment: SEEDED.tools,
  operators: SEEDED.operators,
  materials: SEEDED.sampleTypes,
  // The categories table shows TOP-LEVEL branches only - `wash` is a child of
  // `analysis` (fixtures.json parent_id) and stays hidden until the folder
  // button swaps the selection; it gets its own click check below.
  'categories-recipes': SEEDED.categories.filter((n) => n !== 'wash'),
  'sheets-list': [SEEDED.sheets[0].title, SEEDED.sheets[1].title],
  'view-sheet': [SEEDED.sheets[0].title, 'prep', 'analysis'],
  'event-log': [SEEDED.eventLog],
  messages: [SEEDED.message],
  'profile-administration': ['FEPA', 'FEUB'],
};

export default {
  name: 'read-only',

  async run(runner) {
    const { page } = runner;

    await runner.check('login admin returns 200 (backend origin)', async () => {
      const status = await runner.loginAs(page, ADMIN);
      return status === 200;
    });

    // --- route sweep -----------------------------------------------------------------
    const texts = {};
    for (const [path, sel, label, shell] of ROUTES) {
      await runner.check(`route ${label} renders ${sel}`, async () => {
        await runner.visit(path, { selector: sel, timeoutMs: 25_000 });
        return true;
      });

      // conditional wait for the fixture text before reading innerText once
      const needed = FIXTURE_TEXT[label];
      if (needed) {
        await waitForText(page, needed, { timeoutMs: 20_000 }).catch(() => {});
      }
      if (label === 'view-sheet') {
        await page
          .waitForFunction(() => document.querySelectorAll('app-step').length >= 2, { timeout: 15_000 })
          .catch(() => {});
      }
      texts[label] = await runner.bodyText();

      await runner.check(`route ${label}: topbar + side-nav + breadcrumb chrome`, () =>
        page.evaluate(() => ({
          ok:
            !!document.querySelector('.topbar') &&
            !!document.querySelector('.side-nav') &&
            document.querySelectorAll('.topbar-breadcrumbs .breadcrumb-item').length >= 1,
        })),
      );
      await runner.check(`route ${label}: no expiry overlay`, async () => {
        const r = await textAbsent(page, ['session has expired']);
        return { ok: r.ok, detail: r.ok ? '' : 'expiry overlay text present' };
      });
      if (shell) {
        await runner.check(`route ${label}: page-shell title rendered`, () =>
          page.evaluate(
            () => (document.querySelector('.page-shell-title')?.textContent ?? '').trim().length > 0,
          ),
        );
      }
    }

    // --- fixture visibility (§D2) ------------------------------------------------------
    for (const [label, subs] of Object.entries(FIXTURE_TEXT)) {
      const missing = subs.filter((s) => !(texts[label] ?? '').includes(s));
      await runner.check(
        `fixture visible on ${label}: [${subs.join(', ')}]`,
        missing.length === 0,
        missing.length ? `missing: ${missing.join(', ')} :: ${(texts[label] ?? '').slice(0, 120)}` : '',
      );
    }

    // Nested fixture row: `wash` (child of `analysis`) is only rendered after
    // the row's first button (folder = subcategories) swaps branches_selection.
    await runner.visit('/facilities/categories-recipes/.', { selector: 'app-processes' });
    await runner.check('categories-recipes: nested child (wash) reachable via subcategories button', async () => {
      const rows = await page.$$('table.az-table tbody tr');
      for (const row of rows) {
        const text = await row.evaluate((r) => r.innerText);
        if (!text.includes('analysis')) continue;
        const btn = await row.$('button'); // first row button = subcategories (folder icon)
        if (!btn) throw new Error('analysis row has no action buttons');
        await btn.click();
        await page.waitForFunction(() => document.body.innerText.includes('wash'), { timeout: 8000 });
        return true;
      }
      throw new Error('no analysis row on the categories table');
    });

    // structural re-check of global-settings (the prompt-11 text-length checks
    // proved nothing - assert the real controls instead)
    await runner.visit('/global-settings/.', { selector: 'app-global-settings' });
    // The form lives behind @if(api_response && form) - a skeleton renders
    // first, so wait for the first control instead of racing the API response
    // (first live run failed this check on exactly that race).
    await page.waitForSelector('app-global-settings select', { timeout: 15_000 });
    await runner.check('global-settings: timezone/locale form controls present', () =>
      page.evaluate(
        () =>
          document.querySelectorAll('app-global-settings input, app-global-settings select').length >= 2,
      ),
    );

    // --- quick jump (§D4) ----------------------------------------------------------------
    await runner.visit('/', { selector: 'app-main' });
    await runner.check('quick-jump: code 1001 navigates to the sheet route', async () => {
      // TWO .input boxes on home: the text search (first) and the numeric
      // goto/code box (type=number, formcontrolname=code -> gotoFormSubmit).
      // Typing into the search box navigates to /experiments/sheets/<q>/. and
      // never reaches /experiments/sheet/<code>/. - select the code input.
      const input = await page.$('input[formcontrolname="code"]');
      if (!input) throw new Error('no quick-jump (code) input on home');
      await input.click();
      await page.keyboard.type('1001', { delay: 20 });
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => /experiments\/sheet\/1001/.test(location.pathname), {
        timeout: 15_000,
      });
      return true;
    });

    runner.note('read-only.routesSwept', ROUTES.length);
  },
};