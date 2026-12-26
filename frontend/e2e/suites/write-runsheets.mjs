/**
 * Suite: write - runsheets (§E2) - create a sheet through the real form, add
 * a group and a step, prove persistence across a reload, then delete the
 * group again. Every write is double-verified out-of-band in PostgreSQL.
 *
 * Form quirks respected here:
 *  - createHeaderForm is updateOn:'blur' -> every typed control needs a Tab
 *    (or a focusing click) before it commits to the model.
 *  - title is Validators.required -> the empty-submit probe must surface the
 *    inline .az-notice-danger and NOT navigate.
 *  - groups: add button posts labels[groups.length] (deterministic only after
 *    we overwrite it); save = floppy (button #2 in edit mode); edit mode
 *    auto-exits 3 s after a successful save.
 *  - steps: the add button stays [disabled] (add_disable) until BOTH a
 *    process category and a recipe are selected via (change) events.
 */
import { ADMIN } from '../lib/framework.mjs';
import { waitForText } from '../lib/dom.mjs';

/** Pick the first option whose text matches, by dispatching a real change. */
function selectOptionByText(page, selector, text) {
  return page.evaluate(
    ([sel, wanted]) => {
      const el = document.querySelector(sel);
      if (!el) return `no select ${sel}`;
      const opt = [...el.options].find((o) => o.textContent.trim() === wanted);
      if (!opt) return `no option '${wanted}' in ${sel}`;
      el.selectedIndex = [...el.options].indexOf(opt);
      el.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    },
    [selector, text],
  ).then((r) => (r === true ? true : Promise.reject(new Error(String(r)))));
}

export default {
  name: 'write:runsheets',

  async run(runner) {
    const { page } = runner;
    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    // --- create the sheet ---------------------------------------------------------
    await runner.visit('/experiments/new-sheet/.', { selector: 'app-new-runsheet' });

    await runner.check('new sheet: empty title blocks submit with an inline danger notice', async () => {
      await page.click('app-new-runsheet .buttons.is-centered button');
      await page.waitForSelector('app-new-runsheet .az-notice-danger', { timeout: 6000 });
      return page.url().includes('/experiments/new-sheet/');
    });

    await page.select('select[formcontrolname="prefix"]', 'B');
    await page.click('input[formcontrolname="title"]'); // blurs prefix -> commits
    await page.type('input[formcontrolname="title"]', 'E2E Live Sheet');
    await page.keyboard.press('Tab'); // blurs title -> commits (updateOn blur)
    await page.click('app-new-runsheet .buttons.is-centered button');

    let code = null;
    await runner.check('new sheet: created and navigated to the sheet view', async () => {
      await page.waitForFunction(() => /experiments\/sheet\/\d+/.test(location.pathname), {
        timeout: 25_000,
      });
      code = page.url().match(/sheet\/(\d+)/)[1];
      await page.waitForSelector('app-view-runsheet', { timeout: 20_000 });
      await waitForText(page, ['E2E Live Sheet']);
      return true;
    });
    if (!code) throw new Error('could not extract the new sheet code from the URL');
    runner.note('write-runsheets.newSheetCode', code);

    await runner.check('new sheet: create double-verified in DB', () =>
      runner.dbCount('runsheets_header', `code=${code} and title='E2E Live Sheet'`) === 1,
    );
    const headerId = runner.dbSql(`select id from runsheets_header where code=${code}`);

    // --- add a group -----------------------------------------------------------------
    await page.waitForSelector('app-groups button', { timeout: 20_000 });
    await runner.check('runsheets: group edit mode opens', async () => {
      await page.evaluate(() => document.querySelector('app-groups .buttons button')?.click()); // pen-ruler
      // A fresh sheet starts with ZERO groups (probed): edit mode then shows
      // the plus/floppy-disk/xmark toolbar but no label inputs until the next
      // check adds the first group. Wait for the edit toolbar, not for inputs.
      await page.waitForFunction(
        () => {
          const icons = [...document.querySelectorAll('app-groups .buttons button fa-icon')].map((i) =>
            i.getAttribute('icon'),
          );
          return icons.includes('floppy-disk') || icons.includes('xmark');
        },
        { timeout: 10_000 },
      );
      return true;
    });

    const formsBefore = await page.evaluate(
      () => document.querySelectorAll('app-groups input[formcontrolname="label"]').length,
    );
    await runner.check('runsheets: add-group button appends a fresh form row', async () => {
      await page.evaluate(
        () => document.querySelectorAll('app-groups .buttons button')[0].click(), // plus
      );
      await page.waitForFunction(
        (n) => document.querySelectorAll('app-groups input[formcontrolname="label"]').length === n + 1,
        { timeout: 12_000 },
        formsBefore,
      );
      return true;
    });

    // overwrite the auto label and set the size on the NEW (last) form row.
    // Run #3 lesson: triple-click + type is NOT deterministic here - the
    // selection can be lost while Angular re-renders, and the typed text is
    // then INSERTED into the auto label (run #3 produced group 'AZZ', not
    // 'ZZ'). Set the value through the DOM + a real input event instead - the
    // same pattern write-scheduling uses for the booking time inputs.
    await page.evaluate(() => {
      const inputs = [...document.querySelectorAll('app-groups input[formcontrolname="label"]')];
      const el = inputs[inputs.length - 1];
      if (!el) throw new Error('no label input to overwrite');
      el.value = 'ZZ';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await page.keyboard.press('Tab'); // blur the label control so it commits
    // size is updateOn:'blur' (groups.component.ts buildForms) - a synthetic
    // input event alone never commits it, and the floppy click below is a
    // synthetic el.click() that does not move focus, so the model would keep
    // the old size and the size=7 DB check would fail. Focus the input, set the
    // value deterministically, then Tab so a REAL blur commits '7' (the same
    // blur-before-save rule write-scheduling uses for code/previous_id).
    await page.evaluate(() => {
      const inputs = [...document.querySelectorAll('app-groups input[formcontrolname="size"]')];
      const el = inputs[inputs.length - 1];
      if (!el) throw new Error('no size input');
      el.focus();
      el.value = '7';
      el.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await page.keyboard.press('Tab'); // real blur -> updateOn:'blur' commits '7'
    await page.evaluate(() => document.querySelectorAll('app-groups .buttons button')[1].click()); // floppy

    await runner.check('runsheets: group ZZ saved - visible in view mode (auto-exit after 3 s)', async () => {
      await page.waitForFunction(() => {
        const g = document.querySelector('app-groups');
        return (
          g &&
          g.innerText.includes('ZZ') &&
          !g.querySelector('input[formcontrolname="label"]')
        );
      }, { timeout: 20_000 });
      return true;
    });
    await runner.check('runsheets: group double-verified in DB', () =>
      runner.dbCount('runsheets_group', `header_id_id='${headerId}' and label='ZZ' and size=7`) === 1,
    );

    // --- add a step (category -> recipe -> plus) ---------------------------------------
    await page.waitForSelector('app-steps .level-right select', { timeout: 20_000 });
    const stepsBefore = await page.evaluate(() => document.querySelectorAll('app-step').length);

    await runner.check('runsheets: step added after category + recipe selection', async () => {
      // the add button must stay disabled until both selects are committed
      const addDisabledBefore = await page.evaluate(() => {
        const bs = document.querySelectorAll('app-steps .level-right button');
        return bs[bs.length - 1]?.hasAttribute('disabled');
      });
      if (!addDisabledBefore) throw new Error('add button was never disabled - gating contract changed?');

      // pick a root category that actually has recipes (prep -> mix-30, analysis -> measure-1h)
      const catSel = 'app-steps .level-right select:nth-of-type(1)';
      const roots = await page.evaluate((sel) => {
        const el = document.querySelector(sel);
        return el ? [...el.options].filter((o) => !o.hidden).map((o) => o.textContent.trim()) : [];
      }, catSel);
      if (!roots.length) throw new Error('no root categories offered');
      let picked = false;
      for (const root of roots) {
        await selectOptionByText(page, catSel, root);
        const hasRecipes = await page.waitForFunction(
          () => {
            const sels = document.querySelectorAll('app-steps .level-right select');
            return sels[1] && [...sels[1].options].some((o) => !o.hidden && o.textContent.trim());
          },
          { timeout: 4000 },
        ).then(() => true).catch(() => false);
        if (hasRecipes) {
          picked = true;
          break;
        }
      }
      if (!picked) throw new Error('no root category offered any recipe');

      await page.evaluate(() => {
        const sels = document.querySelectorAll('app-steps .level-right select');
        const opt = [...sels[1].options].find((o) => !o.hidden && o.textContent.trim());
        sels[1].selectedIndex = [...sels[1].options].indexOf(opt);
        sels[1].dispatchEvent(new Event('change', { bubbles: true }));
      });
      await page.waitForFunction(() => {
        const bs = document.querySelectorAll('app-steps .level-right button');
        return bs[bs.length - 1] && !bs[bs.length - 1].hasAttribute('disabled');
      }, { timeout: 8000 });

      await page.evaluate(() => {
        const bs = document.querySelectorAll('app-steps .level-right button');
        bs[bs.length - 1].click(); // plus -> addStepFormSubmit
      });
      await page.waitForFunction(
        (n) => document.querySelectorAll('app-step').length > n,
        { timeout: 15_000 },
        stepsBefore,
      );
      return true;
    });
    await runner.check('runsheets: step double-verified in DB', () =>
      runner.dbCount('runsheets_step', `header_id_id='${headerId}'`) === stepsBefore + 1,
    );

    // --- persistence across a full reload ----------------------------------------------
    await runner.check('runsheets: group + step survive a reload', async () => {
      await runner.gotoFE('/experiments/sheets/.');
      await waitForText(page, ['E2E Live Sheet']);
      await runner.gotoFE(`/experiments/sheet/${code}/.`);
      await page.waitForSelector('app-view-runsheet', { timeout: 20_000 });
      await waitForText(page, ['ZZ']);
      await page.waitForFunction(
        (n) => document.querySelectorAll('app-step').length === n,
        { timeout: 15_000 },
        stepsBefore + 1,
      );
      return true;
    });
    await runner.check('runsheets: reload state matches DB (ZZ group + step count)', () =>
      runner.dbCount('runsheets_group', `header_id_id='${headerId}' and label='ZZ'`) === 1 &&
      runner.dbCount('runsheets_step', `header_id_id='${headerId}'`) === stepsBefore + 1,
    );

    // --- delete the group again (confirm modal) ------------------------------------------
    await runner.check('runsheets: group ZZ deleted through the confirm modal', async () => {
      await page.evaluate(() => document.querySelector('app-groups .buttons button').click()); // pen-ruler
      await page.waitForSelector('app-groups input[formcontrolname="label"]', { timeout: 10_000 });
      // run #2 died here with "no ZZ row in edit mode": the row search ran in
      // the same tick the edit mode toggled, before Angular had committed the
      // form values to the inputs. Poll for the row instead of assuming.
      await page.waitForFunction(() => {
        const rows = [...document.querySelectorAll('app-groups tr')];
        return rows.some(
          (r) => r.querySelector('input[formcontrolname="label"]')?.value.trim() === 'ZZ',
        );
      }, { timeout: 10_000 });
      await page.evaluate(() => {
        const rows = [...document.querySelectorAll('app-groups tr')];
        const row = rows.find((r) => r.querySelector('input[formcontrolname="label"]')?.value.trim() === 'ZZ');
        if (!row) throw new Error('no ZZ row in edit mode (after polling)');
        row.querySelector('button')?.click(); // trash -> askConfirmDelete
      });
      await page.waitForSelector('app-groups button.az-btn-danger', { timeout: 8000 }); // confirm modal
      await page.click('app-groups button.az-btn-danger');
      await page.waitForFunction(
        () => !document.querySelector('app-groups button.az-btn-danger'),
        { timeout: 12_000 },
      );
      await page.waitForFunction(
        () => !document.querySelector('app-groups')?.innerText.includes('ZZ'),
        { timeout: 12_000 },
      );
      return true;
    });
    await runner.check('runsheets: group delete double-verified in DB', () =>
      runner.dbCount('runsheets_group', `header_id_id='${headerId}' and label='ZZ'`) === 0,
    );
  },
};