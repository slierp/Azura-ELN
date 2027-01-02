/**
 * Suite: write - scheduling (§E3) - create a tool booking through the real
 * mouse-coordinate gantt, prove it in the DB, prove the cancel path writes
 * nothing, then edit and delete it through the edit-schedule dialogs.
 *
 * Grid facts this suite relies on (verified against the components):
 *  - the booking and edit views live inside scheduling-master behind
 *    `view_mode`; the deep links `/schedules/schedule/add/.` and
 *    `/schedules/schedule/edit/.` drive it through handleNavigation() (the
 *    `:id` route param), and each is a fresh load with fresh schedule data.
 *    (`/schedules/create-schedule/.` renders app-create-schedule, NOT the
 *    gantt - the first live run waited for app-make-booking there and crashed.)
 *  - rows: `tbody tr` and the overlay `.time-sch-section-container` divs are
 *    both `filterRowItems()` in the same order -> container[i] <-> row[i].
 *  - clickSelect() opens the position_selected dialog; the modal's code /
 *    previous_id / start / stop are plain form controls, so the click only
 *    has to land on the TOOLA container - the times are set explicitly.
 *  - the UI previous_id is 1-based: submit() sends previous_id-1, and the
 *    stored ToolItem resolves code/previous_id through step_id -> header.
 *    UI previous_id=2 + code=1001 -> the analysis step of sheet 1001 ->
 *    item text 'A1001 #2', unique on the TOOLA row (the fixture's '#2' is
 *    on OP1, the fixture TOOLA item is '#1').
 *  - ToolItem has no code/previous_id columns: DB proofs join
 *    toolitem -> step -> header.
 */
import { ADMIN } from '../lib/framework.mjs';
import { sleep } from '../lib/config.mjs';

// Real column names (information_schema, probed): the FK columns carry the
// Django _id suffix - scheduling_toolitem.object_id_id / step_id_id and
// runsheets_step.header_id_id. (user_id is a real column, no suffix.)
const TOOLA_JOIN = `
  from scheduling_toolitem ti
  join resources_tool t on t.id = ti.object_id_id
  join runsheets_step s on s.id = ti.step_id_id
  join runsheets_header h on h.id = s.header_id_id`;

/**
 * The gantt overlay containers live in the row's OWN table wrapper
 * (.time-sch-content-wrap > table + .time-sch-section-wrapper), 1:1 with
 * filterRowItems(). Document-wide index matching is WRONG: hidden CDK overlay
 * grid copies add unrelated .time-sch-section-container divs (measured 18
 * document-wide vs 6 in app-make-booking), so conts[idx] can be a 0x0 hidden
 * element. Every lookup below resolves row -> table -> wrapper -> cont[idx].
 */

/**
 * Resolve the TOOLA row's gantt container, VISIBLE-FIRST. Hidden CDK overlay
 * grid copies put 0x0 containers in the document (measured run #3: 15
 * doc-wide vs 5 inside app-make-booking), so the first row match can be a
 * hidden copy whose container has no size - clicking it hits (0,0). Returns
 * { x, y, items } of the first TOOLA container with real size, else null.
 */
function toolaCont(page, tag) {
  return page.evaluate((t) => {
    const rows = [...document.querySelectorAll(`${t} tbody tr`)];
    for (const row of rows) {
      if (!row.querySelector('td.time-sch-section')?.textContent.includes('TOOLA')) continue;
      const table = row.closest('table');
      const wrap = table?.parentElement.querySelector(':scope > .time-sch-section-wrapper');
      const conts = wrap ? [...wrap.querySelectorAll('.time-sch-section-container')] : [];
      const cont = conts[[...table.querySelectorAll('tbody tr')].indexOf(row)];
      if (!cont) continue;
      const r = cont.getBoundingClientRect();
      if (!r.width || !r.height) continue; // hidden CDK overlay copy
      const itemEls = [...cont.querySelectorAll('.time-sch-item')];
      return {
        rect: { left: r.left, width: r.width, top: r.top, height: r.height },
        items: itemEls.map((i) => i.textContent.trim()),
        // [leftPct, rightPct] of each item (style.left/width are % of the
        // container) - used to pick an EMPTY click slot (see clickToolaContainer).
        occupied: itemEls.map((i) => {
          const l = parseFloat(i.style.left) || 0;
          return [l, l + (parseFloat(i.style.width) || 0)];
        }),
      };
    }
    return null;
  }, tag);
}

/** Number of gantt items rendered on the TOOLA row of `tag`. */
async function toolaItemCount(page, tag) {
  const info = await toolaCont(page, tag);
  return info ? info.items.length : -1;
}

/** Real mouse click on an EMPTY slot of the TOOLA row's container (clickSelect). */
async function clickToolaContainer(page, tag) {
  const info = await toolaCont(page, tag);
  if (!info) throw new Error('no visible TOOLA container');
  // Click an EMPTY slot. Clicking an existing .time-sch-item fires
  // ignoreClickSelect, which sets ignore_click and SUPPRESSES the next
  // clickSelect - so the position_selected dialog never opens (run #4: the
  // cancel-path click at a fixed 40% landed on the freshly created 09:00-11:00
  // item). Scan for an unoccupied percentage of the container width.
  const { rect, occupied } = info;
  let pct = null;
  for (let p = 5; p <= 95; p += 5) {
    if (!occupied.some(([l, r]) => p >= l - 3 && p <= r + 3)) { pct = p; break; }
  }
  if (pct === null) throw new Error('TOOLA container fully occupied - no empty slot');
  await page.mouse.click(rect.left + (rect.width * pct) / 100, rect.top + rect.height / 2);
}

/**
 * Fill one `<app-datetime-field>` (the locale-aware date/time entry widget).
 *
 * These dialogs used to hold a native `<input type="datetime-local">` whose
 * value could be set and committed with a `change` event. The replacement keeps
 * `formcontrolname` on the HOST element and commits when its inner input blurs
 * (same moment the native control fired `change`), so a fill has to set the
 * inner text, fire `input` (the draft) and then `blur` (the commit). ISO
 * (`2026-01-02T08:00`) is accepted in every session locale - only the display
 * is locale-formatted, never the parsing.
 */
async function setDatetimeField(page, scope, name, value) {
  await page.evaluate(
    ([s, n, v]) => {
      const el = document.querySelector(`${s} app-datetime-field[formcontrolname="${n}"] input`);
      if (!el) throw new Error(`no ${n} datetime field under ${s}`);
      el.value = v;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('blur'));
    },
    [scope, name, value],
  );
}

/**
 * Fill the position_selected dialog's form controls.
 *
 * code/previous_id are `updateOn: 'blur'` controls (make-booking.component.ts
 * ngOnInit): ONLY a real blur commits them. Run #3 proved both synthetic input
 * events and plain typing leave the control at 0 until blur, so the save
 * button's `[disabled]="code?.value === 0 || previous_id?.value === 0"` stayed
 * true forever. They get the real user path: click -> select() -> type -> Tab.
 * start/stop are `<app-datetime-field>`s (see setDatetimeField): the ISO string
 * is typed into the inner input and committed with a blur.
 */
async function fillBookingModal(page, { previousId, code, start, stop }) {
  for (const [name, value] of [
    ['previous_id', String(previousId)],
    ['code', String(code)],
  ]) {
    const sel = `app-make-booking .modal.is-active input[formcontrolname="${name}"]`;
    await page.waitForSelector(sel, { timeout: 8000 });
    await page.click(sel);
    await page.evaluate((s) => document.querySelector(s).select(), sel);
    await page.type(sel, value);
    await page.keyboard.press('Tab'); // blur -> updateOn:'blur' commits
  }
  await setDatetimeField(page, 'app-make-booking .modal.is-active', 'start', start);
  await setDatetimeField(page, 'app-make-booking .modal.is-active', 'stop', stop);
}

/** DB proof helper: count booking rows on TOOLA matching a WHERE fragment. */
function toolaBookingCount(runner, where) {
  return Number(runner.dbSql(`select count(*) ${TOOLA_JOIN} where t.name='TOOLA' and ${where}`));
}

export default {
  name: 'write:scheduling',

  async run(runner) {
    const { page } = runner;
    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    const today = await page.evaluate(() => {
      const d = new Date();
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    });

    // --- make-booking: grid up --------------------------------------------------------
    await runner.visit('/schedules/schedule/add/.', { selector: 'app-make-booking:not([hidden])' });
    await page.waitForFunction(
      () => document.querySelectorAll('app-make-booking .time-sch-section').length >= 4,
      { timeout: 20_000 },
    );
    await page.evaluate(
      () => document.querySelectorAll('app-make-booking .buttons.is-centered button')[1].click(), // today
    );

    await runner.check('scheduling: blocking grid renders grey cells for TOOLB (availability_set)', () =>
      page.evaluate(
        () => document.querySelectorAll('app-make-booking .time-sch-item.has-background-grey').length >= 1,
      ),
    );

    const domBefore = await toolaItemCount(page, 'app-make-booking');
    const dbBefore = runner.dbCount(
      'scheduling_toolitem',
      `object_id_id in (select id from resources_tool where name='TOOLA')`,
    );
    if (domBefore < 0) throw new Error('TOOLA row not rendered');

    // --- create the booking -------------------------------------------------------------
    await clickToolaContainer(page, 'app-make-booking');
    await page.waitForSelector('app-make-booking .modal-card', { timeout: 8000 });
    await fillBookingModal(page, {
      previousId: 2,
      code: 1001,
      start: `${today}T09:00`,
      stop: `${today}T11:00`,
    });
    await runner.check('booking: save enabled once code and step are set', async () => {
      // Scope to the ACTIVE modal (hidden CDK overlay copies carry their own
      // .modal-card-foot) and poll: the [disabled] binding reads the committed
      // control values (code?.value === 0 || previous_id?.value === 0), so it
      // flips only after change detection runs post-blur.
      await page.waitForFunction(
        () => {
          const b = document.querySelector('app-make-booking .modal.is-active .modal-card-foot button');
          return !!b && !b.hasAttribute('disabled');
        },
        { timeout: 8000 },
      );
      return true;
    });
    await page.click('app-make-booking .modal.is-active .modal-card-foot button');

    await runner.check('booking: dialog closes and the item renders on the TOOLA row', async () => {
      await page.waitForFunction(() => !document.querySelector('app-make-booking .modal-card'), {
        timeout: 15_000,
      });
      // poll through the shared visible-first resolver (hidden overlay copies)
      const deadline = Date.now() + 15_000;
      for (;;) {
        const info = await toolaCont(page, 'app-make-booking');
        if (info?.items.some((i) => i.includes('#2'))) return true;
        if (Date.now() > deadline) throw new Error('no #2 item on the TOOLA row within 15 s');
        await new Promise((r) => setTimeout(r, 500));
      }
    });
    await runner.check('booking: create double-verified in DB (TOOLA + 1001 + step#2 + 2h span)', () =>
      toolaBookingCount(
        runner,
        `h.code=1001 and s.previous_id=1 and extract(epoch from (ti.stop - ti.start)) = 7200`,
      ) === 1 &&
      runner.dbCount('scheduling_toolitem', `object_id_id in (select id from resources_tool where name='TOOLA')`) ===
        dbBefore + 1,
    );

    // --- cancel path: Escape must write nothing ------------------------------------------
    await runner.check('booking: cancelling the dialog (Escape) writes nothing', async () => {
      await clickToolaContainer(page, 'app-make-booking');
      await page.waitForSelector('app-make-booking .modal-card', { timeout: 8000 });
      await fillBookingModal(page, {
        previousId: 2,
        code: 1001,
        start: `${today}T12:00`,
        stop: `${today}T13:00`,
      });
      await page.keyboard.press('Escape');
      await page.waitForFunction(() => !document.querySelector('app-make-booking .modal-card'), {
        timeout: 8000,
      });
      const domAfter = await toolaItemCount(page, 'app-make-booking');
      const dbAfter = runner.dbCount(
        'scheduling_toolitem',
        `object_id_id in (select id from resources_tool where name='TOOLA')`,
      );
      return domAfter === domBefore + 1 && dbAfter === dbBefore + 1;
    });

    // --- edit through edit-schedule ---------------------------------------------------------
    await runner.visit('/schedules/schedule/edit/.', { selector: 'app-edit-schedule:not([hidden])' });
    await page.waitForFunction(
      () => document.querySelectorAll('app-edit-schedule .time-sch-section').length >= 4,
      { timeout: 20_000 },
    );
    await page.evaluate(
      () => document.querySelectorAll('app-edit-schedule .buttons.is-centered button')[1].click(), // today
    );

    await runner.check('booking: edit dialog opens on the booked item', async () => {
      const clicked = await page.evaluate(() => {
        const rows = [...document.querySelectorAll('app-edit-schedule tbody tr')];
        for (const row of rows) {
          if (!row.querySelector('td.time-sch-section')?.textContent.includes('TOOLA')) continue;
          const table = row.closest('table');
          const wrap = table?.parentElement.querySelector(':scope > .time-sch-section-wrapper');
          const conts = wrap ? [...wrap.querySelectorAll('.time-sch-section-container')] : [];
          const cont = conts[[...table.querySelectorAll('tbody tr')].indexOf(row)];
          if (!cont) continue;
          const r = cont.getBoundingClientRect();
          if (!r.width || !r.height) continue; // hidden CDK overlay copy
          const item = [...cont.querySelectorAll('.time-sch-item')].find((i) => i.textContent.includes('#2'));
          if (!item) continue;
          // The editItem handler sits on .time-sch-item-content
          // (edit-schedule.component.html), NOT on the outer .time-sch-item -
          // click the inner content or the dialog never opens.
          (item.querySelector('.time-sch-item-content') ?? item).click();
          return true;
        }
        return false;
      });
      if (!clicked) throw new Error('no #2 item on a visible TOOLA row of the edit page');
      await page.waitForSelector('app-edit-schedule .modal-card', { timeout: 8000 });
      return true;
    });

    await runner.check('booking: stop<=start is rejected with a danger toast, dialog stays open', async () => {
      await setDatetimeField(page, 'app-edit-schedule .modal-card', 'stop', `${today}T08:00`); // before the 09:00 start
      await page.click('app-edit-schedule .modal-card-foot button'); // save
      await page.waitForSelector('app-notice-host .az-notice-danger', { timeout: 8000 });
      return page.evaluate(() => !!document.querySelector('app-edit-schedule .modal-card'));
    });
    await runner.check('booking: rejected edit wrote nothing (still a 2h span)', () =>
      toolaBookingCount(
        runner,
        `h.code=1001 and s.previous_id=1 and extract(epoch from (ti.stop - ti.start)) = 7200`,
      ) === 1,
    );

    await runner.check('booking: item edited to a 3h span and saved', async () => {
      // formatDateTimeInput() defers a 300ms clamp-patch of start/stop after
      // every (change) on those inputs. The stop<=start check above set
      // stop=08:00, scheduling a patch that clamps stop back to the 09:00
      // start (limitDateTimeInputStartEnd: stop<start -> stop=start). If that
      // patch lands after the set below, submit() reads stop<=start, shows the
      // danger toast and never issues /edit-schedule-item (run #4: api.log had
      // the create POST but no edit). Let the pending patch settle first.
      await sleep(400);
      await setDatetimeField(page, 'app-edit-schedule .modal-card', 'stop', `${today}T12:00`);
      // Let THIS change's clamp-patch settle too (a no-op for the valid
      // 09:00-12:00 range; it re-formats stop to ...T12:00:00), then confirm
      // the committed value survived before saving. The field shows the value
      // in the session format (`12:00` or `12:00 PM`), so match on the clock.
      await sleep(400);
      const stopVal = await page.evaluate(
        () =>
          document.querySelector('app-edit-schedule .modal-card app-datetime-field[formcontrolname="stop"] input')
            ?.value ?? null,
      );
      if (!stopVal || !stopVal.includes('12:00')) {
        throw new Error(`stop did not commit to 12:00 before save (got "${stopVal}")`);
      }
      await page.click('app-edit-schedule .modal-card-foot button'); // save = footer buttons[0]
      try {
        await page.waitForFunction(
          () => !document.querySelector('app-edit-schedule app-datetime-field[formcontrolname="stop"]'),
          { timeout: 15_000 },
        );
      } catch (err) {
        // Surface why submit() did not close the dialog: saving=true swaps the
        // footer for aria-busy spinners; a danger toast means it rejected the
        // span; otherwise dump the committed start/stop it saw.
        const diag = await page.evaluate(() => ({
          saving: !!document.querySelector('app-edit-schedule .modal-card-foot button[aria-busy="true"]'),
          danger: !!document.querySelector('app-notice-host .az-notice-danger'),
          start: document.querySelector('app-edit-schedule .modal-card app-datetime-field[formcontrolname="start"] input')?.value ?? null,
          stop: document.querySelector('app-edit-schedule .modal-card app-datetime-field[formcontrolname="stop"] input')?.value ?? null,
        }));
        throw new Error(
          `save did not close the edit dialog (saving=${diag.saving}, dangerToast=${diag.danger}, start=${diag.start}, stop=${diag.stop})`,
        );
      }
      return true;
    });
    await runner.check('booking: edit double-verified in DB (3h span, old span gone)', () =>
      toolaBookingCount(
        runner,
        `h.code=1001 and s.previous_id=1 and extract(epoch from (ti.stop - ti.start)) = 10800`,
      ) === 1 &&
      toolaBookingCount(
        runner,
        `h.code=1001 and s.previous_id=1 and extract(epoch from (ti.stop - ti.start)) = 7200`,
      ) === 0,
    );

    // --- delete ------------------------------------------------------------------------------
    await runner.check('booking: item deleted through the edit dialog and gone from the grid', async () => {
      const clicked = await page.evaluate(() => {
        const rows = [...document.querySelectorAll('app-edit-schedule tbody tr')];
        for (const row of rows) {
          if (!row.querySelector('td.time-sch-section')?.textContent.includes('TOOLA')) continue;
          const table = row.closest('table');
          const wrap = table?.parentElement.querySelector(':scope > .time-sch-section-wrapper');
          const conts = wrap ? [...wrap.querySelectorAll('.time-sch-section-container')] : [];
          const cont = conts[[...table.querySelectorAll('tbody tr')].indexOf(row)];
          if (!cont) continue;
          const r = cont.getBoundingClientRect();
          if (!r.width || !r.height) continue; // hidden CDK overlay copy
          const item = [...cont.querySelectorAll('.time-sch-item')].find((i) => i.textContent.includes('#2'));
          if (!item) continue;
          // editItem handler is on .time-sch-item-content, not .time-sch-item.
          (item.querySelector('.time-sch-item-content') ?? item).click();
          return true;
        }
        return false;
      });
      if (!clicked) throw new Error('no #2 item on a visible TOOLA row before delete');
      await page.waitForSelector('app-edit-schedule .modal-card', { timeout: 8000 });
      // Idle footer order is [0]=save, [1]=CANCEL, [2]=delete - the old code
      // clicked buttons[1], i.e. cancelEdit(), so no /delete-schedule-item was
      // ever sent (run #4: api.log had neither). Pick delete by its trash icon
      // on the VISIBLE dialog (hidden CDK overlay copies carry their own
      // footers), falling back to index 2.
      await page.evaluate(() => {
        const cards = [...document.querySelectorAll('app-edit-schedule .modal-card')];
        const card = cards.find((c) => {
          const r = c.getBoundingClientRect();
          return r.width > 0 && r.height > 0 && !!c.querySelector('app-datetime-field[formcontrolname="stop"]');
        });
        if (!card) throw new Error('no visible edit dialog before delete');
        const btns = [...card.querySelectorAll('.modal-card-foot button')];
        const del = btns.find((b) => b.querySelector('svg[data-icon="trash"]')) ?? btns[2];
        if (!del) throw new Error(`edit dialog footer has ${btns.length} buttons, no delete button`);
        if (del.hasAttribute('disabled')) throw new Error('delete button is disabled (edit_enabled false?)');
        del.click();
      });
      await page.waitForFunction(
        () => !document.querySelector('app-edit-schedule app-datetime-field[formcontrolname="stop"]'),
        { timeout: 15_000 },
      );
      await page.waitForFunction(
        () => {
          const rows = [...document.querySelectorAll('app-edit-schedule tbody tr')];
          for (const row of rows) {
            if (!row.querySelector('td.time-sch-section')?.textContent.includes('TOOLA')) continue;
            const table = row.closest('table');
            const wrap = table?.parentElement.querySelector(':scope > .time-sch-section-wrapper');
            const conts = wrap ? [...wrap.querySelectorAll('.time-sch-section-container')] : [];
            const cont = conts[[...table.querySelectorAll('tbody tr')].indexOf(row)];
            if (!cont) continue;
            const r = cont.getBoundingClientRect();
            if (!r.width || !r.height) continue; // hidden CDK overlay copy
            return ![...cont.querySelectorAll('.time-sch-item')].some((i) => i.textContent.includes('#2'));
          }
          return true; // no visible TOOLA row at all - also a pass
        },
        { timeout: 15_000 },
      );
      return true;
    });
    await runner.check('booking: delete double-verified in DB (back to baseline)', () =>
      runner.dbCount(
        'scheduling_toolitem',
        `object_id_id in (select id from resources_tool where name='TOOLA')`,
      ) === dbBefore &&
      toolaBookingCount(
        runner,
        `h.code=1001 and s.previous_id=1 and extract(epoch from (ti.stop - ti.start)) = 10800`,
      ) === 0,
    );
  },
};