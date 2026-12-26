/**
 * Suite: responsive (§D10) - 390x844 AND 768x1024: the drawer opens with
 * role=dialog and Escape closes it, and the four heavy screens have no
 * horizontal scroll (documentElement.scrollWidth <= innerWidth). Desktop
 * chrome (hamburger hidden, side-nav visible) closes the suite.
 *
 * The drawer (#mobile-nav-drawer) is a plain role=dialog div with cdkTrapFocus
 * + autoCapture and a body.style.overflow scroll lock, so the shared dialog
 * contract applies - except tabindex=-1, which is an appDialog convention:
 * CDK's trap never writes it onto the host (verified in the installed
 * @angular/cdk _focus-trap-chunk.mjs), hence requireTabindex: false.
 *
 * The hamburger is display:none >=1024px, inline-flex <=1023px
 * (topbar.component.css) - both test viewports are below the breakpoint.
 */
import { ADMIN } from '../lib/framework.mjs';
import { assertDialogContract } from '../lib/dialog.mjs';

const VIEWPORTS = [
  { width: 390, height: 844, label: '390x844' },
  { width: 768, height: 1024, label: '768x1024' },
];

/** §D10: dashboard, materials list, run-sheet view, scheduling screen. */
const OVERFLOW_ROUTES = [
  ['/', 'app-main'],
  ['/facilities/materials/.', 'app-samples'],
  ['/experiments/sheet/1001/.', 'app-view-runsheet'],
  ['/schedules/schedule/.', 'app-scheduling-master'],
];

export default {
  name: 'responsive',

  async run(runner) {
    const { page } = runner;

    await runner.check('login admin returns 200', async () => (await runner.loginAs(page, ADMIN)) === 200);

    for (const vp of VIEWPORTS) {
      await page.setViewport({ width: vp.width, height: vp.height }); // puppeteer API (setViewportSize is Playwright's)
      await runner.visit('/', { selector: 'app-topbar' });

      await runner.check(`[${vp.label}] hamburger visible, drawer closed (aria-expanded=false)`, () =>
        page.evaluate(() => {
          const burger = document.querySelector('.topbar-hamburger');
          if (!burger) return false;
          return getComputedStyle(burger).display !== 'none' && burger.getAttribute('aria-expanded') === 'false';
        }),
      );

      await runner.check(`[${vp.label}] drawer opens with the dialog contract (Escape closes)`, () =>
        assertDialogContract(
          runner,
          `drawer@${vp.label}`,
          async () => {
            // real click focuses the hamburger - return it as the restoration
            // target (the pre-click activeElement, body, is not)
            const handle = await page.evaluateHandle(() => document.querySelector('.topbar-hamburger'));
            await page.click('.topbar-hamburger');
            await page.waitForSelector('#mobile-nav-drawer', { timeout: 8000 });
            return handle;
          },
          { expectEscape: true, requireTabindex: false },
        ),
      );

      await runner.check(`[${vp.label}] aria-expanded flips back to false after Escape`, () =>
        page
          .waitForFunction(
            () => document.querySelector('.topbar-hamburger')?.getAttribute('aria-expanded') === 'false',
            { timeout: 8000 },
          )
          .then(() => true),
      );

      await runner.check(`[${vp.label}] backdrop click closes the drawer`, async () => {
        await page.click('.topbar-hamburger');
        await page.waitForSelector('#mobile-nav-drawer', { timeout: 8000 });
        await page.click('.drawer-backdrop');
        await page.waitForFunction(() => !document.querySelector('#mobile-nav-drawer'), { timeout: 8000 });
        return true;
      });

      for (const [path, selector] of OVERFLOW_ROUTES) {
        await runner.check(`[${vp.label}] no horizontal scroll on ${path}`, async () => {
          await runner.visit(path, { selector });
          return page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
          );
        });
      }
    }

    // --- desktop chrome ----------------------------------------------------------------
    await page.setViewport({ width: 1600, height: 900 });
    await runner.visit('/', { selector: 'nav.side-nav' });

    await runner.check('desktop 1600px: hamburger hidden, side-nav visible', () =>
      page.evaluate(() => {
        const burger = document.querySelector('.topbar-hamburger');
        const nav = document.querySelector('nav.side-nav');
        if (!burger || !nav) return false;
        return getComputedStyle(burger).display === 'none' && getComputedStyle(nav).display !== 'none';
      }),
    );

    await runner.check('desktop 1600px: no drawer element rendered while closed', async () =>
      !(await page.$('#mobile-nav-drawer')),
    );
  },
};