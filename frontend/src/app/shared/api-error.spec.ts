import { describeApiError } from './api-error';

/**
 * Prompt 09 C.1 — `describeApiError` (prompt 03 defect B2) had no spec.
 *
 * These are the shapes the 72 former error handlers crashed on: DRF JSON
 * errors, plain-string bodies, gateway HTML pages, empty bodies and network
 * failures. The function must always return something useful and must never
 * throw.
 */
describe('describeApiError (prompt 03 B2)', () => {
  // The fallback callers pass is `apiresponses.noresponse` ("No response from server").
  const FB = 'No response from server';

  it('prefers the DRF `detail` over `message` and prefixes a numeric status', () => {
    expect(describeApiError({ status: 400, error: { detail: 'Name is required' } }, FB))
      .toBe('400 Name is required');
    expect(describeApiError({ status: 400, error: { detail: 'd', message: 'm' } }, FB))
      .toBe('400 d');
    expect(describeApiError({ status: 500, error: { message: 'boom' } }, FB))
      .toBe('500 boom');
  });

  it('uses a plain-text body and skips gateway HTML pages', () => {
    expect(describeApiError({ status: 404, error: 'Not found' }, FB))
      .toBe('404 Not found');
    // A 502 gateway page is HTML, not message material: statusText wins …
    expect(describeApiError(
      { status: 502, statusText: 'Bad Gateway', error: '<html><body>Bad Gateway</body></html>' }, FB))
      .toBe('502 Bad Gateway');
    // … and without one, the caller's fallback is used (status still prefixed).
    expect(describeApiError(
      { status: 502, error: '<html><body>Bad Gateway</body></html>' }, FB))
      .toBe('502 No response from server');
  });

  it('falls back to statusText, then to the caller fallback', () => {
    expect(describeApiError({ status: 500, statusText: 'Internal Server Error' }, FB))
      .toBe('500 Internal Server Error');
    expect(describeApiError({ status: 500, statusText: '   ' }, FB))
      .toBe('500 No response from server');
    expect(describeApiError(undefined, FB)).toBe(FB);
    expect(describeApiError(null, FB)).toBe(FB);
    expect(describeApiError({}, FB)).toBe(FB);
  });

  it('never prefixes a missing, zero or negative status, and trims detail', () => {
    expect(describeApiError({ status: 0, error: { detail: 'x' } }, FB)).toBe('x');
    expect(describeApiError({ status: -1, error: 'x' }, FB)).toBe('x');
    expect(describeApiError({ error: { detail: '  spaced  ' } }, FB)).toBe('spaced');
  });

  it('survives network failures (TypeError and ProgressEvent-shaped bodies)', () => {
    // Angular turns a network failure into an HttpErrorResponse with status 0
    // and a ProgressEvent (or similar) body — neither carries usable text, so
    // the fallback is what the user sees. The function must not throw.
    expect(describeApiError(new TypeError('fetch failed'), FB)).toBe(FB);
    expect(describeApiError({ status: 0, statusText: '', error: {} }, FB)).toBe(FB);
  });
});