import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { Observable } from 'rxjs';
import { ApiClient, computeBackendUrl } from '../api-client';
import { createStaticFixtures } from './static-fixtures';

/**
 * Demo-build `ApiClient` (prompt 04, cluster F — Option A). Serves canned
 * fixtures instead of talking to a backend, reproducing the old
 * `*.service.static.ts` subclasses exactly — including their 300 ms
 * `setTimeout` response delay and their per-endpoint payload quirks (see
 * static-fixtures.ts for the fidelity notes).
 *
 * The static build wires this in through `app.config.static.ts`, which
 * replaces `app.config.ts` via one `fileReplacements` entry; the live build
 * never imports this module, so the fixtures stay out of its chunks.
 */
@Injectable({ providedIn: 'root' })
export class StaticApi implements ApiClient {
  /** Mirrors the old `staticResponse` delay so loading states behave alike. */
  private static readonly RESPONSE_DELAY_MS = 300;

  private readonly fixtures = createStaticFixtures();
  readonly baseUrl: string;

  constructor(@Inject(DOCUMENT) doc: Document) {
    this.baseUrl = computeBackendUrl(doc);
  }

  private respond<T>(produce: () => T): Observable<T> {
    return new Observable<T>((subscriber) => {
      const timer = setTimeout(() => {
        try {
          subscriber.next(produce());
          subscriber.complete();
        } catch (error) {
          subscriber.error(error);
        }
      }, StaticApi.RESPONSE_DELAY_MS);
      return () => clearTimeout(timer);
    });
  }

  get<T = Object>(path: string): Observable<T> {
    return this.respond<T>(() => this.fixtures.route<T>('GET', path, undefined));
  }

  post<T = Object>(path: string, body?: unknown): Observable<T> {
    return this.respond<T>(() => this.fixtures.route<T>('POST', path, body));
  }

  put<T = Object>(path: string, body?: unknown): Observable<T> {
    return this.respond<T>(() => this.fixtures.route<T>('PUT', path, body));
  }

  delete<T = Object>(path: string): Observable<T> {
    return this.respond<T>(() => this.fixtures.route<T>('DELETE', path, undefined));
  }
}