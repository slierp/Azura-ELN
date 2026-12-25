import { Observable } from 'rxjs';
import { DOCUMENT } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { RunsheetsService } from './runsheets.service';
import { computeBackendUrl } from '../core/api-client';

/**
 * Prompt 09 C.2 — was a "should be created" stub. Every public HTTP method is
 * pinned through `HttpTestingController`: URL (`baseUrl + path`), verb,
 * payload and `withCredentials` (the auth mechanism). Note the positional
 * bodies: `getRunsheetData` sends the header id, `moveStep` sends the
 * `[stepId, moveBy]` pair, `deleteGroup`/`deleteStep` send bare ids (cluster G).
 */
describe('RunsheetsService (API surface — prompt 09)', () => {
  let service: RunsheetsService;
  let httpMock: HttpTestingController;
  let base: string;

  /** `[method, verb, path, args, body, checkBody]`. */
  const CALLS: Array<[string, string, string, unknown[], unknown, boolean]> = [
    ['createHeader', 'PUT', '/create-header', [{ title: 'H' }], { title: 'H' }, true],
    ['createRandomHeaders', 'PUT', '/create-random-headers', [5], 5, true],
    ['getHeaders', 'PUT', '/get-headers', [{ page: 0 }], { page: 0 }, true],
    ['editHeader', 'POST', '/edit-header', [{ id: 1 }], { id: 1 }, true],
    ['reassignHeader', 'POST', '/reassign-header', [{ header_id: 1, to_user: 'ab' }], { header_id: 1, to_user: 'ab' }, true],
    ['deleteHeader', 'POST', '/delete-header', [{ header_id: 1 }], { header_id: 1 }, true],
    ['addGroup', 'POST', '/add-group', [{ header_id: 1, label: 'g' }], { header_id: 1, label: 'g' }, true],
    ['editGroups', 'PUT', '/edit-groups', [[{ id: 2 }]], [{ id: 2 }], true],
    ['deleteGroup', 'POST', '/delete-group', [9], 9, true],
    ['addStep', 'POST', '/add-step', [{ header_id: 1 }], { header_id: 1 }, true],
    ['editStep', 'POST', '/edit-step', [{ id: 3 }], { id: 3 }, true],
    ['deleteStep', 'POST', '/delete-step', [3], 3, true],
    ['moveStep', 'POST', '/move-step', [[1, -1]], [1, -1], true],
    ['startstopStep', 'POST', '/startstop-step', [3], 3, true],
    ['cancelStartStep', 'POST', '/cancelstart-step', [3], 3, true],
    ['addNote', 'POST', '/add-note', [{ step_id: 4 }], { step_id: 4 }, true],
    ['deleteNote', 'POST', '/delete-note', [{ id: 4 }], { id: 4 }, true],
    ['getRunsheetData', 'PUT', '/get-runsheet-data', [42], 42, true],
    ['getUserProfile', 'GET', '/user_profile', [], undefined, false],
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    service = TestBed.inject(RunsheetsService);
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

  it('groupsChange/stepsChange/csvExport forward to their outputs', () => {
    const groups: unknown[] = [];
    const steps: unknown[] = [];
    let csv = false;
    service.onGroupsChange.subscribe((value) => groups.push(value));
    service.onStepsChange.subscribe((value) => steps.push(value));
    service.onCSVExport.subscribe((value) => { csv = value; });

    service.groupsChange('g');
    service.stepsChange('s');
    service.csvExport();

    expect(groups).toEqual(['g']);
    expect(steps).toEqual(['s']);
    expect(csv).toBeTrue();
  });
});
