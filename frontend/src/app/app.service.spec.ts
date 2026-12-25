import { TestBed } from '@angular/core/testing';
import { DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { AppService } from './app.service';
import { computeBackendUrl } from './core/api-client';

describe('AppService', () => {
  let service: AppService;

  // B7: getCookie replaced the magic-offset cookie parsing in
  // app.component.core.ts (expiration / account type) and app.service.core.ts
  // (deleteCookieIfPresent). These tests cover well-formed, quoted (Django
  // SimpleCookie), absent, empty and malformed cookie jars.
  function createWithCookies(cookie: string): AppService {
    // The helper is called more than once per spec file; TestBed must be reset
    // between instantiations or configureTestingModule throws NG0201-style.
    TestBed.resetTestingModule();
    const doc = {
      cookie,
      location: { origin: 'http://localhost' },
      defaultView: null,
    } as unknown as Document;

    TestBed.configureTestingModule({
      providers: [
        { provide: DOCUMENT, useValue: doc },
        { provide: HttpClient, useValue: {} },
      ],
    });
    return TestBed.inject(AppService);
  }

  it('should be created', () => {
    service = createWithCookies('');
    expect(service).toBeTruthy();
  });

  describe('getCookie', () => {
    it('reads bare cookie values', () => {
      service = createWithCookies('foo=bar; baz=qux');
      expect(service.getCookie('foo')).toBe('bar');
      expect(service.getCookie('baz')).toBe('qux');
    });

    it('unwraps quoted values as produced by Django SimpleCookie', () => {
      service = createWithCookies('expiration="2026-12-24 10:00:00+00:00"; type=RgcZHHLmtHvgPX6');
      expect(service.getCookie('expiration')).toBe('2026-12-24 10:00:00+00:00');
      expect(service.getCookie('type')).toBe('RgcZHHLmtHvgPX6');
    });

    it('returns null for an absent cookie', () => {
      service = createWithCookies('foo=bar');
      expect(service.getCookie('missing')).toBeNull();
    });

    it('returns null for an empty cookie jar', () => {
      service = createWithCookies('');
      expect(service.getCookie('foo')).toBeNull();
    });

    it('trims whitespace around entries and returns "" for an empty value', () => {
      service = createWithCookies('  foo=bar ;');
      expect(service.getCookie('foo')).toBe('bar');
      service = createWithCookies('foo=');
      expect(service.getCookie('foo')).toBe('');
    });

    it('returns a malformed single-quoted value unchanged instead of throwing', () => {
      service = createWithCookies('foo="bar');
      expect(service.getCookie('foo')).toBe('"bar');
    });

    it('does not match a cookie whose name merely starts with the given name', () => {
      service = createWithCookies('expiration-x=1; expiration=2');
      expect(service.getCookie('expiration')).toBe('2');
    });
  });

  // Prompt 09 C.2: logout is AppService's one HTTP call (through the
  // API_CLIENT abstraction). Pin its verb, path, the deliberately non-empty
  // {} body and the credentials flag.
  describe('logout', () => {
    it('POSTs /logout with a {} body and withCredentials', () => {
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
      const app = TestBed.inject(AppService);
      const httpMock = TestBed.inject(HttpTestingController);
      const base = computeBackendUrl(TestBed.inject(DOCUMENT));

      app.logout().subscribe();

      const req = httpMock.expectOne(`${base}/logout`);
      expect(req.request.method).toBe('POST');
      // The {} body is intentional (see app.service.core.ts): some browsers
      // refuse to clear cookies on a bodyless POST.
      expect(req.request.body).toEqual({});
      expect(req.request.withCredentials).toBeTrue();
      req.flush({});
      httpMock.verify();
    });
  });
});