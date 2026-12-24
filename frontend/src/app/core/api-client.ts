import { Injectable, InjectionToken, DOCUMENT, isDevMode, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

/**
 * Thin HTTP abstraction the service layer composes (prompt 04, cluster F —
 * Option A, user decision 2026-12-24).
 *
 * Before: every service core injected `HttpClient`, repeated
 * `{ withCredentials: true }`, built URLs from `AppService.getBackendURL()`,
 * and the demo build swapped in four `*.service.static.ts` fixture
 * subclasses via seven `fileReplacements`. Now services call this interface
 * and the demo build provides `StaticApi` (core/static/static-api.ts)
 * instead — one replacement (`app.config.static.ts`), fixtures out of the
 * app chunks (lazily imported module).
 *
 * The `T = Object` defaults mirror the old untyped `http.get(url)` calls so
 * un-annotated service methods keep inferring `Observable<Object>`.
 *
 * Error mapping deliberately stays where it is today (components call
 * `describeApiError` on the raw `HttpErrorResponse`): wrapping errors here
 * would change what component error handlers receive, and prompt 04 must
 * not alter behaviour.
 */
export interface ApiClient {
  /** Backend base URL — same value `AppService.getBackendURL()` returns. */
  readonly baseUrl: string;
  get<T = Object>(path: string): Observable<T>;
  post<T = Object>(path: string, body?: unknown): Observable<T>;
  put<T = Object>(path: string, body?: unknown): Observable<T>;
  delete<T = Object>(path: string): Observable<T>;
}

/**
 * The `AppServiceCore.backend_URL` rule in one place, shared by both
 * ApiClient implementations (HttpApiClient cannot inject AppService —
 * AppServiceCore.logout composes the ApiClient, so that would be a cycle).
 */
export function computeBackendUrl(doc: Document): string {
  return isDevMode() ? 'http://localhost:8000/api' : `${doc.location.origin}/backend/api`;
}

const WITH_CREDENTIALS = { withCredentials: true };

@Injectable({ providedIn: 'root' })
export class HttpApiClient implements ApiClient {
  private http = inject(HttpClient);
  private doc = inject(DOCUMENT);
  readonly baseUrl: string = computeBackendUrl(this.doc);

  get<T = Object>(path: string): Observable<T> {
    return this.http.get<T>(`${this.baseUrl}${path}`, WITH_CREDENTIALS);
  }

  post<T = Object>(path: string, body?: unknown): Observable<T> {
    return this.http.post<T>(`${this.baseUrl}${path}`, body, WITH_CREDENTIALS);
  }

  put<T = Object>(path: string, body?: unknown): Observable<T> {
    return this.http.put<T>(`${this.baseUrl}${path}`, body, WITH_CREDENTIALS);
  }

  delete<T = Object>(path: string): Observable<T> {
    return this.http.delete<T>(`${this.baseUrl}${path}`, WITH_CREDENTIALS);
  }
}

/**
 * DI token for the active ApiClient. The root factory default (`HttpApiClient`)
 * keeps bare TestBeds working without app config; the static demo build
 * overrides it with `StaticApi` in `app.config.static.ts`.
 */
export const API_CLIENT = new InjectionToken<ApiClient>('API_CLIENT', {
  providedIn: 'root',
  factory: () => inject(HttpApiClient),
});