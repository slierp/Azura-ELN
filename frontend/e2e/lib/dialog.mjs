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
 * @param {number} [opts.focusTimeoutMs=6000]  budget of the conditional wait
 *   for the trap's deferred initial focus (see the focus comment below).
 * @returns {Promise<boolean>} true when the dialog opened (contract checks ran)
 */
export async function assertDialogContract(
  runner,
  label,
  openFn,
  { expectEscape = true, requireTabindex = true, focusTimeoutMs = 6000 } = {},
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
        bodyLocked:
          document.body.style.overflow === 'hidden' ||
          getComputedStyle(document.body).overflow === 'hidden',
        stillThere: !!document.querySelector(sel),
      };
    },
    handle,
    DIALOG_SEL,
  );

  // Focus is a CONDITION, not a snapshot: the directive defers the trap's
  // initial focus (`Promise.resolve()` + CDK `focusInitialElementWhenReady`,
  // which waits for the zone to stabilise and for the dialog to contain a
  // tabbable element). On the scheduling overlays the gantt is still filling
  // in when the overlay opens, so an instant `el.contains(activeElement)` read
  // reported false on a perfectly correct dialog (measured: view-timeline
  // fullscreen), while the same site sampled after its rows rendered was
  // focused within the first millisecond. Poll with a bounded budget instead
  // and keep the observed delay visible in the report.
  const focusT0 = Date.now();
  let focusInside = false;
  let focusTrail = '';
  try {
    await page.waitForFunction(
      (sel) => {
        const el = document.querySelector(sel);
        return !!el && el.contains(document.activeElement);
      },
      { timeout: focusTimeoutMs, polling: 50 },
      DIALOG_SEL,
    );
    focusInside = true;
  } catch {
    focusInside = false;
    // A failure here is intermittent (seen once in a full run on the timeline
    // fullscreen overlay, green in the isolated one), so the report must carry
    // the evidence: where focus actually sat, twice a second for a second.
    focusTrail = await page
      .evaluate((sel) => {
        const el = document.querySelector(sel);
        const one = () => {
          const a = document.activeElement;
          if (!a) return 'null';
          const cls = a.className ? '.' + String(a.className).trim().split(/\s+/).join('.') : '';
          const tag = `${a.tagName.toLowerCase()}${a.id ? '#' + a.id : ''}${cls}`;
          return el && el.contains(a) ? `IN:${tag}` : tag;
        };
        return new Promise((resolve) => {
          const samples = [];
          const t = setInterval(() => {
            samples.push(one());
            if (samples.length >= 4) {
              clearInterval(t);
              resolve(samples.join(' -> '));
            }
          }, 250);
        });
      }, DIALOG_SEL)
      .catch((e) => `trail unavailable: ${e.message}`);
  }
  snap.focusInside = focusInside;
  snap.focusMs = Date.now() - focusT0;
  snap.focusTrail = focusTrail;

  await runner.check(
    `${label}: role=dialog + aria-modal=true${requireTabindex ? ' + tabindex=-1' : ''}`,
    snap.role === 'dialog' && snap.modal === 'true' && (!requireTabindex || snap.tabindex === '-1'),
    JSON.stringify({ role: snap.role, modal: snap.modal, tabindex: snap.tabindex }),
  );
  await runner.check(`${label}: accessible name present`, snap.name.length > 0, `name='${snap.name}'`);
  await runner.check(
    `${label}: focus moved inside`,
    snap.focusInside,
    snap.focusInside
      ? `trap initial focus after ${snap.focusMs} ms`
      : `no focus inside the dialog within ${focusTimeoutMs} ms; focus trail: ${snap.focusTrail}`,
  );
  // Slow focus is not a failure but must stay visible: it is the signature of
  // the deferred CDK `focusInitialElementWhenReady()` on a still-rendering grid.
  if (snap.focusInside && snap.focusMs > 500) {
    runner.note(`dialog.${label}.focusMs`, snap.focusMs);
  }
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
        // what element actually holds focus after the close, and whether the
        // expected opener is still in the document (a re-rendered toolbar
        // detaches the handle the click happened on).
        activeDesc: (() => {
          const a = document.activeElement;
          if (!a) return 'null';
          const cls = a.className ? '.' + String(a.className).trim().split(/\s+/).join('.') : '';
          return `${a.tagName.toLowerCase()}${a.id ? '#' + a.id : ''}${cls}`;
        })(),
        openerDesc: (() => {
          if (!opener || opener === document.body) return opener === document.body ? 'body' : 'null';
          const cls = opener.className ? '.' + String(opener.className).trim().split(/\s+/).join('.') : '';
          const name = opener.getAttribute('aria-label') || opener.textContent?.trim().slice(0, 20) || '';
          return `${opener.tagName.toLowerCase()}${opener.id ? '#' + opener.id : ''}${cls}` +
            (name ? ` text='${name}'` : '') + (opener.isConnected ? '' : ' DETACHED');
        })(),
      }),
      openerHandle,
      DIALOG_SEL,
    );
    await runner.check(`${label}: scroll lock released after close`, after.lockReleased);
    await runner.check(
      `${label}: focus restored to opener`,
      after.focusRestored,
      `activeElement=${after.activeDesc} expected=${after.openerDesc}`,
    );
  }

  return true; // the dialog opened; every contract check above is registered
}

/** True when at least one dialog is currently open (for stack tests). */
export async function anyDialogOpen(page) {
  return page.evaluate((sel) => !!document.querySelector(sel), DIALOG_SEL);
}

export { DIALOG_SEL };