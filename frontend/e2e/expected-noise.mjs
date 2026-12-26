/**
 * The single-file console/API noise allow-list (prompt 12 §B).
 *
 * `apiHygiene()` fails the run on every console error/warning, pageerror and
 * /api/ response >= 400 that is not listed here. Each entry is a regex with a
 * one-line reason - an entry may only exist for noise that is *expected and
 * explained*, never to silence a defect. Patterns are matched against both
 * the raw text and "<status> <url>" for API noise.
 */
export const EXPECTED_NOISE = [
  {
    pattern: /^403 .*\/api\//,
    reason:
      'privileges suite: deliberate probes of admin-gated endpoints as the non-staff ' +
      'fixture user - 403 is the expected denial; any 5xx still fails the hygiene check',
  },
  {
    pattern: /^Failed to load resource.*\/favicon\.ico$/,
    reason:
      'loginAs opens the backend origin (http://localhost:<api-port>/healthz) to PUT ' +
      '/api/login - Chrome requests /favicon.ico there and the bare Django backend 404s ' +
      'it. The app origin serves favicon.ico (public/) and /assets/favicon-*.png ' +
      '(src/assets), so any OTHER failed resource - including this one from the app ' +
      'origin - still fails the hygiene check.',
  },
  {
    pattern: /^401 .*\/api\/get-globals/,
    reason:
      'EVERY suite: loginAs() opens the app origin WITHOUT a session first (the ' +
      'framework.mjs-documented pre-login load) and the app boot probes get-globals ' +
      'before PUT /api/login succeeds, so the 401 is a login-flow artifact - measured ' +
      'exactly once per suite in run #3 (the session suite\'s expired-cookie/cookieless ' +
      'probes add two more). Unscoped because every suite produces it; any OTHER 401/5xx ' +
      'still fails the hygiene check.',
  },
  {
    pattern: /^Failed to load resource.*401.*\/api\/get-globals/,
    reason: 'every suite: the Chrome console variant of the loginAs pre-login get-globals 401 above.',
  },
  {
    pattern: /^ERROR \[object HttpErrorResponse\]$/,
    reason:
      "every suite: the app's API error path logs the pre-login get-globals 401 as an " +
      'HttpErrorResponse during loginAs() boot. A real /api/ 5xx is still caught by the ' +
      'independent API hygiene check (and a real non-API failure also logs an unlisted ' +
      '"Failed to load resource" entry), so this console entry cannot mask a defect.',
  },
  {
    pattern: /^Failed to load resource.*403.*create-tool/,
    suites: ['privileges'],
    reason:
      'privileges suite: the Chrome console variant of the deliberate plain-user ' +
      'create-tool 403 probe (in-page fetch carrying the real plain session).',
  },
  {
    pattern: /^500 .*\/api\/create-tool/,
    suites: ['write:resources'],
    reason:
      'write:resources suite: the deliberate duplicate-name probe - CreateToolView ' +
      "refuses a serializer-invalid body with a BARE DRF APIException (HTTP 500 + " +
      "ErrorDetail 'already exists'; proven by probe10 against the live stack) and the " +
      'suite expects the danger toast; scoped to write:resources so any other 500 ' +
      'still fails the hygiene check.',
  },
  {
    pattern: /^Failed to load resource.*500.*create-tool/,
    suites: ['write:resources'],
    reason:
      'write:resources suite: the Chrome console variant of the deliberate duplicate ' +
      'create-tool 500 above.',
  },
];