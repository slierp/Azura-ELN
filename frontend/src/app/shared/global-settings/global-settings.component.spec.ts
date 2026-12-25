import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DOCUMENT } from '@angular/core';
import { FormControl } from '@angular/forms';
import { HttpTestingController } from '@angular/common/http/testing';

import { GlobalSettingsComponent, urlValidator } from './global-settings.component';
import { computeBackendUrl } from '../../core/api-client';
import { environment } from '../../app.environment';
import { Globals } from '../models/globals.model';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

/**
 * Prompt 09 C.4 — representative settings screen.
 *
 * Was a stub that also missed `...SPEC_IMPORTS` in its TestBed imports — with
 * Angular 22's root-provided `HttpClient` that meant the stub silently fired
 * a *real* request to `http://localhost:8000/api/get-globals` on every run.
 * Now the request is intercepted, flushed through the real `calc()` pipeline
 * and the privilege gating is pinned.
 */
describe('GlobalSettingsComponent (smoke — prompt 09)', () => {
  let component: GlobalSettingsComponent;
  let fixture: ComponentFixture<GlobalSettingsComponent>;
  let httpMock: HttpTestingController;
  let base: string;

  const GLOBALS: Globals = Object.assign(new Globals(), {
    locale: 0,
    globe_area: 6, // 'Europe'
    timezone: 0,
    time: '2026-12-25T10:00:00.000000',
    fileserver_path: 'http://fs.example/',
    enforce_2fa: true,
  });

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [GlobalSettingsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));

    fixture = TestBed.createComponent(GlobalSettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires GET /get-globals
  });

  afterEach(() => {
    fixture.destroy();
    httpMock.verify();
  });

  it('should be created', () => {
    httpMock.expectOne(`${base}/get-globals`).flush(GLOBALS); // settle the init request
    expect(component).toBeTruthy();
  });

  it('creates and shows the skeleton, with the form disabled for a non-admin session', () => {
    // SessionService defaults to the plain-user privilege cookie value.
    expect(component.disabled).toBeTrue();
    // Prompt 07 gate: skeleton until the globals arrive.
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeTruthy();
    // Settle the init request so afterEach's verify() passes.
    httpMock.expectOne(`${base}/get-globals`).flush(GLOBALS);
  });

  it('populates the form and computes locale/timezone/date from the globals', () => {
    const req = httpMock.expectOne(`${base}/get-globals`);
    expect(req.request.method).toBe('GET');
    expect(req.request.withCredentials).toBeTrue();
    req.flush(GLOBALS);
    fixture.detectChanges();

    expect(component.api_response).toBeTrue();
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
    // The form section renders only inside `@if(api_response && form)`.
    expect(fixture.nativeElement.querySelector('section.p-2')).toBeTruthy();

    expect(component.form!.get('locale')!.value).toBe(0);
    expect(component.form!.get('globe_area')!.value).toBe(6);
    expect(component.form!.get('enforce_2fa')!.value).toBeTrue();
    expect(component.globe_area).toBe(environment.globe_areas[6]); // 'Europe'
    expect(component.locale).toBe(environment.locales[0]);         // 'en-GB'
    expect(component.timezone).toMatch(/^Europe\//);                // calc() derived
    expect(component.area_timezones.length).toBeGreaterThan(0);
    expect(component.date).not.toBe('');
    expect(component.time).not.toBe('');
  });

  it('keeps the screen rendered on a backend error (api_response gate)', () => {
    const req = httpMock.expectOne(`${base}/get-globals`);
    req.flush(null, { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();

    // Error path: api_response flips, no globals, skeleton gone — the form
    // renders with the empty ngOnInit values (calc() is not re-run).
    expect(component.api_response).toBeTrue();
    expect(component.globals).toBeNull();
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
    expect(component.date).toBe('');
  });
});

describe('urlValidator (global-settings)', () => {
  it('accepts empty values and absolute URLs, rejects anything else', () => {
    const validate = urlValidator();
    expect(validate(new FormControl(''))).toBeNull();
    expect(validate(new FormControl(null))).toBeNull();
    expect(validate(new FormControl('http://fs.example/'))).toBeNull();
    expect(validate(new FormControl('not a url'))).toEqual({ invalidUrl: true });
  });
});
