/**
 * Suite: write - resources (§E1) - tool + sample-type CRUD against the real
 * backend, each write double-verified out-of-band in PostgreSQL (§E rule:
 * DOM evidence alone never counts as proof of a write).
 *
 * Flows mirror the components exactly:
 *  - tools:  add row in tbody -> addToolFormSubmit; pen -> panel section.az-card;
 *            save = the .page-shell-actions button carrying the floppy-disk
 *            icon (probed order: circle-info, rotate, FLOPPY, eye - the old
 *            nth-of-type(2) picked REFRESH, so every "save" silently re-fetched
 *            and the rename never persisted); delete = ask (az-btn-primary
 *            trash) -> 1 s -> az-btn-danger confirm, all inside the panel.
 *  - samples: same table pattern; panel delete is immediate az-btn-danger.
 * Toasts land in app-notice-host (.az-notice-success / .az-notice-danger).
 */
import { ADMIN } from '../lib/framework.mjs';
import { waitForText, clickRowButton } from '../lib/dom.mjs';

const ADD_ROW_INPUT = 'table input[formcontrolname="name"]';
const ADD_ROW_BUTTON = 'table tbody tr:has(input[formcontrolname="name"]) button';
const PANEL_INPUT = 'section.az-card input[formcontrolname="name"]';
// Icon-based: robust against toolbar order changes; the enabled save button
// precedes its aria-busy spinner twin, and the spinner only renders while a
// save is in flight (never at click time).
const SAVE_BUTTON = '.page-shell-actions button:has(fa-icon[icon="floppy-disk"])';
// Both pages keep the user in the (panel-only) edit view after a successful
// save - tools.component.ts editToolFormsSubmitExec and samples.component.ts
// editSampleTypeFormsSubmit never clear `customization`/`edit_mode`, and the
// edit view HIDES the list table (so the add-row and the text columns the DOM
// checks need are gone). The arrow-left button exits both (stopCustomization /
// edit_mode = false).
const BACK_BUTTON = '.level-right button:has(fa-icon[icon="arrow-left"])';

export default {
  name: 'write:resources',

  async run(runner) {
    const { page } = runner;
    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    // --- equipment: create ----------------------------------------------------------
    await runner.visit('/facilities/equipment/.', { selector: 'app-tools' });
    await waitForText(page, ['TOOLA']);
    const toolBaseline = runner.dbCount('resources_tool');

    await page.click(ADD_ROW_INPUT);
    await page.type(ADD_ROW_INPUT, 'E2ETOOL');
    await page.click(ADD_ROW_BUTTON);

    await runner.check('equipment: created row appears in the list (DOM)', async () => {
      await waitForText(page, ['E2ETOOL']);
      return true;
    });
    await runner.check('equipment: create double-verified in DB', async () => {
      // waitForDbCount, not an instant dbCount: the list re-renders before the
      // POST commits, so the instant read races (see framework.mjs).
      const one = await runner.waitForDbCount('resources_tool', "name='E2ETOOL'", (n) => n === 1);
      const total = await runner.waitForDbCount('resources_tool', 'true', (n) => n === toolBaseline + 1);
      return one === 1 && total === toolBaseline + 1;
    });

    // --- equipment: rename -------------------------------------------------------------
    await clickRowButton(page, 'E2ETOOL', 0); // pen -> customization mode
    await page.waitForSelector(PANEL_INPUT, { timeout: 8000 });
    // deterministic value set: run #3 showed triple-click + type can lose the
    // selection while the panel re-renders (the text then merges with the old
    // value). Set via the DOM + a real input event instead - the pattern
    // write-scheduling uses for its time inputs.
    await page.evaluate(() => {
      const el = document.querySelector('section.az-card input[formcontrolname="name"]');
      if (!el) throw new Error('no name input in the customization panel');
      el.value = 'E2ETOOLX';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await page.click(SAVE_BUTTON);
    // stay-in-edit-view is the component's behaviour (see BACK_BUTTON) - the
    // list table (and its text columns) only comes back after going back.
    await page.click(BACK_BUTTON);

    await runner.check('equipment: rename visible in the list (DOM)', async () => {
      await waitForText(page, ['E2ETOOLX']);
      return true;
    });
    await runner.check('equipment: rename double-verified in DB', async () => {
      // The check that raced in a full live run: the renamed text is visible in
      // the list before the PUT commits, so poll the database instead of
      // reading it once (framework.mjs waitForDbCount).
      const renamed = await runner.waitForDbCount('resources_tool', "name='E2ETOOLX'", (n) => n === 1);
      const oldName = await runner.waitForDbCount('resources_tool', "name='E2ETOOL'", (n) => n === 0);
      return renamed === 1 && oldName === 0;
    });

    // --- equipment: duplicate rejected --------------------------------------------------
    await page.type(ADD_ROW_INPUT, 'E2ETOOLX');
    await page.click(ADD_ROW_BUTTON);
    await runner.check('equipment: duplicate name surfaces a danger toast, no crash', async () => {
      await page.waitForSelector('app-notice-host .az-notice-danger', { timeout: 10_000 });
      return true;
    });
    await runner.check('equipment: duplicate rejected in DB (still exactly one row)', () =>
      runner.dbCount('resources_tool', "name='E2ETOOLX'") === 1,
    );

    // --- equipment: delete ---------------------------------------------------------------
    await clickRowButton(page, 'E2ETOOLX', 0); // pen
    await page.waitForSelector(PANEL_INPUT, { timeout: 8000 });
    await page.click('section.az-card button.az-btn-primary'); // ask delete (1 s -> confirm)
    await page.waitForSelector('section.az-card button.az-btn-danger', { timeout: 8000 });
    await page.click('section.az-card button.az-btn-danger');

    await runner.check('equipment: deleted row disappears (DOM)', async () => {
      await page.waitForFunction(() => !document.body.innerText.includes('E2ETOOLX'), {
        timeout: 15_000,
      });
      return true;
    });
    await runner.check('equipment: delete double-verified in DB', async () => {
      const gone = await runner.waitForDbCount('resources_tool', "name='E2ETOOLX'", (n) => n === 0);
      const total = await runner.waitForDbCount('resources_tool', 'true', (n) => n === toolBaseline);
      return gone === 0 && total === toolBaseline;
    });

    // --- materials: create / edit unit / delete ------------------------------------------
    await runner.visit('/facilities/materials/.', { selector: 'app-samples' });
    await waitForText(page, ['vial']);
    const sampleBaseline = runner.dbCount('resources_sampletype');

    await page.click(ADD_ROW_INPUT);
    await page.type(ADD_ROW_INPUT, 'E2ESAMP');
    await page.click(ADD_ROW_BUTTON);
    await runner.check('materials: created row appears (DOM)', async () => {
      await waitForText(page, ['E2ESAMP']);
      return true;
    });
    await runner.check('materials: create double-verified in DB', () =>
      runner.dbCount('resources_sampletype', "name='E2ESAMP'") === 1 &&
      runner.dbCount('resources_sampletype') === sampleBaseline + 1,
    );

    await clickRowButton(page, 'E2ESAMP', 0); // pen -> edit panel (table hidden)
    await page.waitForSelector('section.az-card input[formcontrolname="unit"]', { timeout: 8000 });
    // deterministic value set (same reason as the tools rename above)
    await page.evaluate(() => {
      const el = document.querySelector('section.az-card input[formcontrolname="unit"]');
      if (!el) throw new Error('no unit input in the edit panel');
      el.value = 'mL';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await page.click(SAVE_BUTTON);
    // edit_mode survives a save (see BACK_BUTTON): go back so the list table
    // renders unit as TEXT - an input value never shows up in innerText.
    await page.click(BACK_BUTTON);
    await runner.check('materials: unit edit visible (DOM)', async () => {
      await waitForText(page, ['mL']);
      return true;
    });
    await runner.check('materials: unit edit double-verified in DB', () =>
      runner.dbCount('resources_sampletype', "name='E2ESAMP' and unit='mL'") === 1,
    );

    await clickRowButton(page, 'E2ESAMP', 0); // pen again -> panel delete is immediate
    await page.waitForSelector('section.az-card button.az-btn-danger', { timeout: 8000 });
    await page.click('section.az-card button.az-btn-danger');
    await runner.check('materials: deleted row disappears (DOM)', async () => {
      await page.waitForFunction(() => !document.body.innerText.includes('E2ESAMP'), {
        timeout: 15_000,
      });
      return true;
    });
    await runner.check('materials: delete double-verified in DB', () =>
      runner.dbCount('resources_sampletype', "name='E2ESAMP'") === 0 &&
      runner.dbCount('resources_sampletype') === sampleBaseline,
    );
  },
};