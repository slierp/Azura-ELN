import { Location } from '@angular/common';

/**
 * Trailing-slash URL convention (prompt 04, cluster H).
 *
 * BACKEND CONTRACT
 * ----------------
 * The Azura backend/nginx serves pages at trailing-slash URLs, and this app's
 * route table declares the legacy `.`-marker form (`profile-settings/.`,
 * `messages/.`, …) so the browser URL keeps the exact trailing slash the
 * backend expects. Angular's first-party `Location.stripTrailingSlash`
 * (a static on `Location`, used by `LocationStrategy.normalize()` — which
 * backs `location.path()` / `isCurrentPathEqualTo()` — and by the router's
 * navigation deduplication) would strip that slash, desynchronising those
 * comparisons from the `/.`-marked route table.
 *
 * The patch installed here redefines the static so every consumer sees a
 * consistent `.`-marked form:
 *
 *   `/messages`      -> `/messages/.`
 *   `/messages/`     -> `/messages/.`
 *   `/messages/.?a=b`-> `/messages/.?a=b/`
 *   `/`              -> ``            (same as the first-party behaviour)
 *
 * QUIRKS (pinned by `trailing-slash.spec.ts`; do not "fix" them casually —
 * behaviour must not change, see prompt 04):
 * 1. Query strings: the URL is first forced to end in `/`, so a URL with a
 *    query string ends up with the marker inserted before the `?` *and* a
 *    trailing `/` after the query (`/x?a=b` -> `/x?a=b/`).
 * 2. The patch is NOT idempotent: a URL that already ends in `/.` becomes
 *    `/./.` . Consumers only ever pass raw route/browser paths through it,
 *    so the double marker never surfaces in practice.
 * 3. Root `/` normalises to the empty string — identical to Angular's own
 *    `stripTrailingSlash('/')`.
 *
 * WHAT BREAKS WITHOUT IT
 * ----------------------
 * `location.path()` / `isCurrentPathEqualTo()` and the router's dedup
 * comparison fall back to plain trailing-slash stripping while the route
 * table still declares `/.` paths: current-path matching and navigation
 * deduplication disagree with the declared routes (duplicate history entries,
 * wrong active-link state). Prompt 03 B1 additionally found that the
 * prerenderer normalises the `.` segment away — `dotlessMirror()` in
 * `app.routes.ts` handles that side; this patch only concerns client-side
 * navigation.
 *
 * NOTE — the sibling `portal/` app took the other route: it dropped the
 * patch for the first-party `TrailingSlashPathLocationStrategy` plus
 * address-bar normalisation (see `portal/src/app/core/url.ts`) and removed
 * its `/.` route suffixes. That migration needs a coordinated route-table
 * change and is deliberately out of scope for prompt 04 ("do not change the
 * public URLs").
 */

/** Marker so the patch is never installed twice (double marker corruption). */
const PATCH_MARKER = '__azuraTrailingSlashPatch';

/**
 * The patched `Location.stripTrailingSlash` body, extracted verbatim from
 * the former module-scope monkey-patch in `app.config.ts`. Exported for
 * unit tests; `original` is the first-party static captured at install time.
 */
export function azuraStripTrailingSlash(url: string, original: (url: string) => string): string {
  if (!url.endsWith('/')) {
    url = url + '/';
  }

  const queryString = url.match(/([^?]*)?(.*)/);

  if (queryString) {
    if (queryString[2].length > 0) {
      return /[^\/]\/$/.test(queryString[1]) ? queryString[1] + '.' + queryString[2] : original(url);
    }
  }

  return /[^\/]\/$/.test(url) ? url + '.' : original(url);
}

/**
 * Install the patch on `Location.stripTrailingSlash` (idempotent: a second
 * call is a no-op while the patch is in place). Returns a restore function
 * that puts the first-party static back — used by the unit tests.
 */
export function installTrailingSlashPatch(): () => void {
  const current = Location.stripTrailingSlash as ((url: string) => string) & Record<string, unknown>;
  if (current[PATCH_MARKER] === true) {
    // Already patched (e.g. app.config re-evaluated in a test bundle).
    return () => { /* nothing to restore */ };
  }

  const original = current;
  const patched = ((url: string) => azuraStripTrailingSlash(url, original)) as
    ((url: string) => string) & Record<string, unknown>;
  patched[PATCH_MARKER] = true;
  Location.stripTrailingSlash = patched;

  return () => {
    if ((Location.stripTrailingSlash as unknown as Record<string, unknown>)[PATCH_MARKER] === true) {
      Location.stripTrailingSlash = original;
    }
  };
}