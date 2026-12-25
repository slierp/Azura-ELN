import { Observable } from 'rxjs';
import { DOCUMENT } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { SharedService } from './shared.service';
import { computeBackendUrl } from '../core/api-client';
import { Profile } from './models/profile.model';

/**
 * Prompt 09 C.2 — was a "should be created" stub. Every public HTTP method is
 * pinned through `HttpTestingController`: URL (`baseUrl + path`), verb,
 * payload and `withCredentials` (the auth mechanism). The backup family shows
 * why the URL check matters: `backup_type` is interpolated into the path
 * (`/get-${type}-backup-status`), so a wrong template would silently hit a
 * different endpoint.
 */
describe('SharedService (API surface — prompt 09)', () => {
  let service: SharedService;
  let httpMock: HttpTestingController;
  let base: string;

  /** `[method, verb, path, args, body, checkBody]`. */
  const CALLS: Array<[string, string, string, unknown[], unknown, boolean]> = [
    ['getUserProfile', 'GET', '/user_profile', [], undefined, false],
    ['editUserProfile', 'PUT', '/user_profile', [{ first_name: 'a' }], { first_name: 'a' }, true],
    ['getAllProfiles', 'GET', '/get-profiles', [], undefined, false],
    ['getAllActiveProfiles', 'GET', '/get-active-profiles', [], undefined, false],
    ['editProfile', 'PUT', '/edit-profile', [{ id: 1 }], { id: 1 }, true],
    ['getGlobalsBackend', 'GET', '/get-globals', [], undefined, false],
    ['editGlobals', 'PUT', '/edit-globals', [{ locale: 0 }], { locale: 0 }, true],
    ['testEmail', 'POST', '/test-email', [{ to: 'x@y.z' }], { to: 'x@y.z' }, true],
    ['adminPasswordResetRequest', 'PUT', '/admin-reset-request', [{ email: 'e' }], { email: 'e' }, true],
    ['sendMessage', 'POST', '/send-message', [{ subject: 's' }], { subject: 's' }, true],
    ['getMessages', 'GET', '/get-messages', [], undefined, false],
    ['deleteMessage', 'PUT', '/delete-message', [2], 2, true],
    ['getUtilizationReport', 'PUT', '/get-utilization-data', [{ start: 'a' }], { start: 'a' }, true],
    // The backup family: backup_type feeds the URL path, not the body.
    ['getBackupStatus', 'GET', '/get-profiles-backup-status', ['profiles'], undefined, false],
    ['createInternalBackup', 'GET', '/create-profiles-internal-backup', ['profiles'], undefined, false],
    ['createExternalBackup', 'GET', '/create-profiles-external-backup', ['profiles'], undefined, false],
    ['restoreBackup', 'PUT', '/restore-profiles-backup', ['profiles', true], true, true],
    ['getEventLogData', 'GET', '/get-profiles-backup-event-log-data', ['profiles'], undefined, false],
    ['clearEventLogData', 'GET', '/clear-profiles-backup-event-log-data', ['profiles'], undefined, false],
    ['resendToken', 'GET', '/resend-token', [], undefined, false],
    ['adminRegister', 'PUT', '/admin-register', [{ username: 'u' }], { username: 'u' }, true],
    ['deleteProfilePicture', 'DELETE', '/delete-profile-picture', [], undefined, false],
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    service = TestBed.inject(SharedService);
    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));
  });

  afterEach(() => httpMock.verify());

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  for (const [method, verb, path, args, body, checkBody] of CALLS) {
    it(`${method}() → ${verb} ${path} with credentials`, () => {
      const callable = (service as unknown as Record<string, (...a: unknown[]) => Observable<unknown>>)[method];
      callable.call(service, ...args).subscribe();

      const req = httpMock.expectOne(`${base}${path}`);
      expect(req.request.method).toBe(verb);
      if (checkBody) {
        expect(req.request.body).toEqual(body);
      } else {
        expect(req.request.body).toBeFalsy();
      }
      // The auth mechanism (prompt 09 C.2): every request carries credentials.
      expect(req.request.withCredentials).toBeTrue();
      req.flush(null);
    });
  }

  it('deleteProfile PUTs the whole profile object (cluster G note)', () => {
    const profile = new Profile();
    profile.id = 7;
    profile.name = 'Ada';

    service.deleteProfile(profile).subscribe();

    const req = httpMock.expectOne(`${base}/delete-profile`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toBe(profile); // same instance — callers pass the object
    expect(req.request.withCredentials).toBeTrue();
    req.flush(null);
  });

  it('editProfilePicture PUTs the FormData untouched', () => {
    const form = new FormData();
    form.append('file', new Blob(['data']), 'avatar.png');

    service.editProfilePicture(form).subscribe();

    const req = httpMock.expectOne(`${base}/edit-profile-picture`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toBe(form); // no JSON re-encoding
    expect(req.request.withCredentials).toBeTrue();
    req.flush(null);
  });

  it('uploadExternalBackup PUTs the upload FormData untouched', () => {
    const form = new FormData();
    form.append('file', new Blob(['data']), 'backup.zip');

    service.uploadExternalBackup('profiles', form).subscribe();

    const req = httpMock.expectOne(`${base}/upload-profiles-external-backup`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toBe(form);
    expect(req.request.withCredentials).toBeTrue();
    req.flush(null);
  });
});
