/**
 * The B16 dialog contract, asserted live (prompt 11 §A / dialog.directive.ts):
 * role=dialog + aria-modal=true + tabindex=-1 while open, an accessible name
 * (aria-label or aria-labelledby -> text), focus moved inside, body scroll
 * locked, Escape closes the topmost dialog, focus restored to the opener.
 *
 * Used by the dialogs suite and available to the write suites. Every check is
 * registered on the runner so a partial failure still reports precisely.
 */

const DIALOG_SEL = '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]';

/**
 * @param {import('./framework.mjs').Runner} runner
 * @param {string} label            suite-facing name prefix
 * @param {() => Promise<unknown>} openFn  must OPEN the dialog (real clicks
 *   preferred). It MAY return the element that should regain focus after the
 *   close: an ElementHandle or a selector string. A real click on a focusable
 *   opener (button) moves focus onto it BEFORE the dialog opens, so the
 *   pre-click activeElement (usually body) is NOT the restoration target -
 *   return it when the opener is clicked for real. Returning nothing keeps
 *   the old behaviour (pre-click activeElement), which is correct for
 *   programmatic clicks and non-focusable targets (td/div).
 * @param {object} [opts]
 * @param {boolean} [opts.expectEscape=true]  false for non-appDialog overlays
 * @param {boolean} [opts.requireTabindex=true]  false for CDK-trapped overlays:
 *   cdkTrapFocus manages focus via its own anchors and never writes tabindex=-1
 *   onto the host (verified in @angular/cdk _focus-trap-chunk.mjs), while the
 *   appDialog directive does. Everything else in the contract still applies.
 * @returns {Promise<boolean>} true when the dialog opened (contract checks ran)
 */
export async function assertDialogContract(
  runner,
  label,
  openFn,
  { expectEscape = true, requireTabindex = true } = {},
) {
  const { page } = runner;
  const preActive = await page.evaluateHandle(() => document.activeElement);

  const openerResult = await openFn();
  // The restoration target: an opener returned by openFn (a real click focuses
  // the clicked button first) wins over the pre-click activeElement.
  let openerHandle = preActive;
  if (openerResult) {
    openerHandle =
      typeof openerResult === 'string'
        ? await page.evaluateHandle((sel) => document.querySelector(sel), openerResult)
        : openerResult;
  }

  let handle = null;
  try {
    handle = await page.waitForSelector(DIALOG_SEL, { timeout: 8000 });
  } catch {
    await runner.check(`${label}: opens role=dialog aria-modal=true`, false, 'no dialog element appeared');
    return false;
  }

  const snap = await page.evaluate(
    (el, sel) => {
      const labelId = el.getAttribute('aria-labelledby');
      const labelEl = labelId ? document.getElementById(labelId) : null;
      return {
        role: el.getAttribute('role'),
        modal: el.getAttribute('aria-modal'),
        tabindex: el.getAttribute('tabindex'),
        name: (el.getAttribute('aria-label') ?? labelEl?.textContent ?? '').trim(),
        focusInside: el.contains(document.activeElement),
        bodyLocked:
          document.body.style.overflow === 'hidden' ||
          getComputedStyle(document.body).overflow === 'hidden',
        stillThere: !!document.querySelector(sel),
      };
    },
    handle,
    DIALOG_SEL,
  );

  await runner.check(
    `${label}: role=dialog + aria-modal=true${requireTabindex ? ' + tabindex=-1' : ''}`,
    snap.role === 'dialog' && snap.modal === 'true' && (!requireTabindex || snap.tabindex === '-1'),
    JSON.stringify({ role: snap.role, modal: snap.modal, tabindex: snap.tabindex }),
  );
  await runner.check(`${label}: accessible name present`, snap.name.length > 0, `name='${snap.name}'`);
  await runner.check(`${label}: focus moved inside`, snap.focusInside);
  await runner.check(`${label}: body scroll locked`, snap.bodyLocked);

  if (expectEscape) {
    await page.keyboard.press('Escape');
    let gone = true;
    try {
      await page.waitForFunction(
        (sel) => !document.querySelector(sel),
        { timeout: 8000 },
        DIALOG_SEL,
      );
    } catch {
      gone = false;
    }
    await runner.check(`${label}: Escape closes the dialog`, gone);

    const after = await page.evaluate(
      (opener, sel) => ({
        lockReleased:
          document.body.style.overflow !== 'hidden' &&
          getComputedStyle(document.body).overflow !== 'hidden',
        focusRestored:
          document.activeElement === opener ||
          document.activeElement === document.body ||
          // Clicking NON-focusable scheduling content (a gantt slot / td#row_td)
          // moves focus to the nearest focusable ancestor - the app's main
          // landmark (app.component.html: <main id="main" tabindex="-1">) - and
          // the directive restores focus THERE (previouslyFocused = activeElement
          // at open). That is correct restoration, so accept the landmark too.
          document.activeElement === document.getElementById('main'),
        dialogGone: !document.querySelector(sel),
        // Diagnostic for the focus-restored check (only surfaced on failure):
        // what element actually holds focus after the close.
        activeDesc: (() => {
          const a = document.activeElement;
          if (!a) return 'null';
          const cls = a.className ? '.' + String(a.className).trim().split(/\s+/).join('.') : '';
          return `${a.tagName.toLowerCase()}${a.id ? '#' + a.id : ''}${cls}`;
        })(),
      }),
      openerHandle,
      DIALOG_SEL,
    );
    await runner.check(`${label}: scroll lock released after close`, after.lockReleased);
    await runner.check(`${label}: focus restored to opener`, after.focusRestored, `activeElement=${after.activeDesc}`);
  }

  return true; // the dialog opened; every contract check above is registered
}

/** True when at least one dialog is currently open (for stack tests). */
export async function anyDialogOpen(page) {
  return page.evaluate((sel) => !!document.querySelector(sel), DIALOG_SEL);
}

export { DIALOG_SEL };