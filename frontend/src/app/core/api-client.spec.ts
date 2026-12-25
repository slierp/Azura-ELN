import { Observable } from 'rxjs';
import { DOCUMENT, isDevMode } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { API_CLIENT, HttpApiClient, computeBackendUrl } from './api-client';

/**
 * Prompt 09 C.2 — `withCredentials` is the app's auth mechanism and, since
 * prompt 04 cluster F, it lives in exactly one place: the ApiClient
 * implementations (`WITH_CREDENTIALS` in core/api-client.ts). These specs pin
 * that every verb of `HttpApiClient` hits `baseUrl + path` with credentials,
 * that bodies pass through untouched, and that the `API_CLIENT` token
 * defaults to `HttpApiClient` (the static demo build overrides the token
 * with `StaticApi` instead — one fileReplacement).
 */
describe('HttpApiClient (prompt 04 cluster F)', () => {
  let client: HttpApiClient;
  let httpMock: HttpTestingController;
  let base: string;

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    client = TestBed.inject(HttpApiClient);
    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));
  });

  afterEach(() => httpMock.verify());

  it('is what the API_CLIENT token resolves to by default', () => {
    expect(TestBed.inject(API_CLIENT)).toBe(client);
  });

  it('computes the backend base URL per the AppServiceCore rule', () => {
    const doc = TestBed.inject(DOCUMENT);
    expect(client.baseUrl).toBe(base);
    // Karma builds are development mode, so the dev branch is what runs here;
    // the production branch is the other arm of the same one-line ternary.
    if (isDevMode()) {
      expect(client.baseUrl).toBe('http://localhost:8000/api');
    } else {
      expect(client.baseUrl).toBe(`${doc.location.origin}/backend/api`);
    }
  });

  const verbs: Array<[method: string, httpMethod: string, path: string, args: unknown[]]> = [
    ['get', 'GET', '/ping', ['/ping']],
    ['post', 'POST', '/echo', ['/echo', { a: 1 }]],
    ['put', 'PUT', '/store', ['/store', { b: 2 }]],
    ['delete', 'DELETE', '/remove', ['/remove']],
  ];

  for (const [method, httpMethod, path, args] of verbs) {
    it(`${method}() hits baseUrl+path with ${httpMethod} and withCredentials`, () => {
      (client as unknown as Record<string, (...a: unknown[]) => Observable<unknown>>)[method](...args)
        .subscribe();

      const req = httpMock.expectOne(`${base}${path}`);
      expect(req.request.method).toBe(httpMethod);
      // The auth mechanism (prompt 09 C.2) — every request carries credentials.
      expect(req.request.withCredentials).toBeTrue();
      if (args.length > 1) {
        expect(req.request.body).toEqual(args[1]);
      }
      req.flush({ ok: true });
    });
  }

  it('passes the body through untouched (no re-encoding)', () => {
    const body = { nested: { list: [1, 2, 3] } };
    client.post('/x', body).subscribe();
    const req = httpMock.expectOne(`${base}/x`);
    expect(req.request.body).toBe(body); // same instance
    req.flush(null);
  });
});