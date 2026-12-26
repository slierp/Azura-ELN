/**
 * Suite: gantt-geometry (§D5) - the B13 header contract, live:
 *  - one header column per calendar day, each cell flex-growing by its REAL
 *    spanMinutes (23/25-hour DST days render narrower/wider, never duplicated
 *    or omitted),
 *  - the finest header row and the day row sum to the same window minutes,
 *  - the seeded 25-real-hour DST changeover item (TOOLA, 25 Oct 2026 local,
 *    seed.py) renders at ~1500 window-minutes wide when the window is
 *    navigated back to it,
 *  - prev/next windowing is stable (prev changes the window, next returns).
 *
 * The gantt renders in session.timezone() = 'Europe/Amsterdam' (the fixture
 * sets no global override), which is exactly the zone seed.py used for the
 * DST item - 25 Oct 2026 00:00 CEST -> 00:00 CET = 1500 real minutes.
 */
import { ADMIN } from '../lib/framework.mjs';

/** Header rows as { grows: number[], text: string } from the live DOM. */
function headerRows(page) {
  return page.evaluate(() => {
    const rows = [...document.querySelectorAll('app-view-schedule .time-sch-header-row')];
    return rows.map((r) => ({
      grows: [...r.querySelectorAll('.time-sch-header-cell')].map((c) => parseFloat(c.style.flexGrow) || 0),
      text: [...r.querySelectorAll('.time-sch-header-cell')].map((c) => c.textContent.trim()).join('|'),
    }));
  });
}

/** The day row: every cell spans a full day (1300-1600 real minutes).
 *  NOTE: >=1 cell - the DEFAULT window is a single day (one 1440-min cell);
 *  the first live run failed here because the guard demanded >=2 cells. */
function dayRow(rows) {
  return rows.find((r) => r.grows.length >= 1 && r.grows.every((g) => g >= 1300 && g <= 1600));
}

/** Click the period tab whose labels are 1/3/1/2 (day, 3day, week, 2weeks). */
async function clickPeriodTab(page, index) {
  const clicked = await page.evaluate((i) => {
    const uls = [...document.querySelectorAll('app-view-schedule .tabs ul')];
    const ul = uls.find((u) => {
      const t = [...u.querySelectorAll('li > a')].map((a) => a.textContent.trim());
      return t.join(',') === '1,3,1,2';
    });
    if (!ul) return false;
    const a = ul.querySelectorAll('li > a')[i];
    if (!a) return false;
    a.click();
    return true;
  }, index);
  if (!clicked) throw new Error('period tabs (1/3/1/2) not found');
}

async function clickNav(page, icon) {
  const clicked = await page.evaluate((ic) => {
    const b = [...document.querySelectorAll('app-view-schedule button')].find((x) =>
      x.querySelector(`fa-icon[icon="${ic}"]`),
    );
    if (!b) return false;
    b.click();
    return true;
  }, icon);
  if (!clicked) throw new Error(`no ${icon} nav button`);
}

/** True when the current window's day row contains a ~1500-minute (DST) cell. */
function dstCellVisible(page) {
  return page
    .waitForFunction(
      () => {
        const rows = [...document.querySelectorAll('app-view-schedule .time-sch-header-row')];
        const day = rows.find((r) => {
          const g = [...r.querySelectorAll('.time-sch-header-cell')].map((c) => parseFloat(c.style.flexGrow) || 0);
          return g.length >= 10 && g.every((x) => x >= 1300 && x <= 1600);
        });
        if (!day) return false;
        // re-parse from the ELEMENT - `day` has no `.grows` property (that only
        // exists on headerRows() results); the first live run threw
        // "undefined.some" inside the predicate here and silently reported
        // "DST never reached" for nine clicks.
        const g = [...day.querySelectorAll('.time-sch-header-cell')].map((c) => parseFloat(c.style.flexGrow) || 0);
        return g.some((x) => Math.abs(x - 1500) <= 5);
      },
      { timeout: 5000 },
    )
    .then(() => true)
    .catch(() => false);
}

export default {
  name: 'gantt-geometry',

  async run(runner) {
    const { page } = runner;
    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    await runner.visit('/schedules/schedule/.', { selector: 'app-scheduling-master' });
    await page.waitForSelector('app-view-schedule', { timeout: 25_000 });
    await page.waitForFunction(
      () => document.querySelectorAll('app-view-schedule .time-sch-section').length >= 4,
      { timeout: 20_000 },
    );

    await runner.check('gantt: >=4 resource rows incl. TOOLA, >=2 item blocks today', () =>
      page.evaluate(() => {
        const el = document.querySelector('app-view-schedule');
        const rows = [...el.querySelectorAll('.time-sch-section')];
        return (
          rows.length >= 4 &&
          rows.some((r) => r.textContent.includes('TOOLA')) &&
          el.querySelectorAll('.time-sch-item').length >= 2
        );
      }),
    );
    await runner.shot('gantt-today');

    // --- header geometry on the default window ---------------------------------------
    await runner.check('gantt: day header row exists with one column per day', async () => {
      const rows = await headerRows(page);
      const day = dayRow(rows);
      if (!day) throw new Error(`no day row found; grows=${JSON.stringify(rows.map((r) => r.grows))}`);
      runner.note('gantt.defaultDayCells', day.grows.length);
      runner.note('gantt.defaultDayMinutes', day.grows.join('+'));
      return day.grows.length >= 1 && day.grows.every((g) => Math.abs(g - 1440) <= 70);
    });

    await runner.check('gantt: finest header row and day row sum to the same window minutes', async () => {
      const rows = await headerRows(page);
      const day = dayRow(rows);
      if (!day) throw new Error('no day row');
      const finest = rows.reduce((a, b) => (b.grows[0] < a.grows[0] ? b : a));
      const sum = (r) => r.grows.reduce((x, y) => x + y, 0);
      return Math.abs(sum(day) - sum(finest)) <= 2;
    });

    // --- two-week window + navigate back to the DST changeover --------------------------
    await clickPeriodTab(page, 3); // 2 weeks
    await runner.check('gantt: two-week window renders one column per calendar day', async () => {
      await page.waitForFunction(
        () => {
          const rows = [...document.querySelectorAll('app-view-schedule .time-sch-header-row')];
          const day = rows.find((r) => {
            const g = [...r.querySelectorAll('.time-sch-header-cell')].map((c) => parseFloat(c.style.flexGrow) || 0);
            return g.length >= 10 && g.every((x) => x >= 1300 && x <= 1600);
          });
          return !!day;
        },
        { timeout: 15_000 },
      );
      const day = dayRow(await headerRows(page));
      runner.note('gantt.twoweekDayCells', day.grows.length);
      return day.grows.length === 14 || day.grows.length === 15;
    });

    // prev until the window contains 25 Oct 2026 (its day cell spans 1500 minutes)
    let dstFound = false;
    for (let i = 0; i < 9 && !dstFound; i++) {
      // eslint-disable-next-line no-await-in-loop
      await clickNav(page, 'chevron-left');
      // eslint-disable-next-line no-await-in-loop
      dstFound = await dstCellVisible(page);
    }
    await runner.check('gantt: prev-windowing reaches the Oct-2026 DST changeover (1500-min day cell)', dstFound);
    if (!dstFound) return; // everything below depends on this window

    await runner.shot('gantt-dst-twoweeks');

    await runner.check('gantt: DST day cell is 1500 min, neighbours 1440, axis sums still match', async () => {
      const rows = await headerRows(page);
      const day = dayRow(rows);
      const dst = day.grows.filter((g) => Math.abs(g - 1500) <= 5).length;
      const normal = day.grows.filter((g) => Math.abs(g - 1440) <= 5).length;
      const finest = rows.reduce((a, b) => (b.grows[0] < a.grows[0] ? b : a));
      const sum = (r) => r.grows.reduce((x, y) => x + y, 0);
      runner.note('gantt.dstCells', `${dst}x1500 + ${normal}x1440`);
      return dst === 1 && normal >= 12 && Math.abs(sum(day) - sum(finest)) <= 2;
    });

    await runner.check('gantt: seeded 25h DST item renders ~1500 window-minutes wide on TOOLA', () =>
      page.evaluate(() => {
        const el = document.querySelector('app-view-schedule');
        const rows = [...el.querySelectorAll('.time-sch-section')];
        const idx = rows.findIndex((r) => r.textContent.includes('TOOLA'));
        const cont = el.querySelectorAll('.time-sch-section-container')[idx];
        if (!cont) return false;
        const dayRows = [...el.querySelectorAll('.time-sch-header-row')].filter((r) => {
          const g = [...r.querySelectorAll('.time-sch-header-cell')].map((c) => parseFloat(c.style.flexGrow) || 0);
          return g.length >= 10 && g.every((x) => x >= 1300 && x <= 1600);
        });
        const totalMinutes = [...dayRows[0].querySelectorAll('.time-sch-header-cell')].reduce(
          (a, c) => a + (parseFloat(c.style.flexGrow) || 0),
          0,
        );
        return [...cont.querySelectorAll('.time-sch-item')].some((item) => {
          const widthMin = (parseFloat(item.style.width) / 100) * totalMinutes;
          return Math.abs(widthMin - 1500) <= 30 && !item.classList.contains('has-background-grey');
        });
      }),
    );

    // --- prev/next stability ---------------------------------------------------------------
    await runner.check('gantt: prev moves the window, next returns to the identical one', async () => {
      // the header snapshot query must exist verbatim in the page context -
      // closures over outer helpers do not survive waitForFunction serialization
      const snapQuery = () =>
        [...document.querySelectorAll('app-view-schedule .time-sch-header-row')]
          .map((r) => [...r.querySelectorAll('.time-sch-header-cell')].map((c) => c.textContent.trim()).join('|'))
          .join('//');
      const before = await page.evaluate(snapQuery);
      await clickNav(page, 'chevron-left');
      await page.waitForFunction(
        (snap) =>
          [...document.querySelectorAll('app-view-schedule .time-sch-header-row')]
            .map((r) => [...r.querySelectorAll('.time-sch-header-cell')].map((c) => c.textContent.trim()).join('|'))
            .join('//') !== snap,
        { timeout: 10_000 },
        before,
      );
      await clickNav(page, 'chevron-right');
      await page.waitForFunction(
        (snap) =>
          [...document.querySelectorAll('app-view-schedule .time-sch-header-row')]
            .map((r) => [...r.querySelectorAll('.time-sch-header-cell')].map((c) => c.textContent.trim()).join('|'))
            .join('//') === snap,
        { timeout: 10_000 },
        before,
      );
      return true;
    });
  },
};