import { Observable } from 'rxjs';
import { DOCUMENT } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { SchedulingService } from './scheduling.service';
import { computeBackendUrl } from '../core/api-client';

/**
 * Prompt 09 C.2 — was a "should be created" stub. Every public HTTP method is
 * pinned through `HttpTestingController`: URL (`baseUrl + path`), verb,
 * payload and `withCredentials` (the auth mechanism).
 */
describe('SchedulingService (API surface — prompt 09)', () => {
  let service: SchedulingService;
  let httpMock: HttpTestingController;
  let base: string;

  /** `[method, verb, path, args, body, checkBody]`. */
  const CALLS: Array<[string, string, string, unknown[], unknown, boolean]> = [
    ['getScheduleCreationSettings', 'GET', '/get-schedule-creation-settings', [], undefined, false],
    ['editSchedulePriorityList', 'PUT', '/edit-priority-list', [{ x: 1 }], { x: 1 }, true],
    ['createSchedule', 'PUT', '/create-schedule', [{ name: 'S' }], { name: 'S' }, true],
    ['clearSchedule', 'PUT', '/clear-schedule', [{ id: 1 }], { id: 1 }, true],
    ['stopSignalScheduling', 'GET', '/stop-signal-scheduling', [], undefined, false],
    ['editItem', 'POST', '/edit-schedule-item', [{ id: 2 }], { id: 2 }, true],
    ['deleteItem', 'POST', '/delete-schedule-item', [{ id: 2 }], { id: 2 }, true],
    ['addItem', 'POST', '/add-schedule-item', [{ header_id: 3 }], { header_id: 3 }, true],
    ['getRecurringUpdate', 'GET', '/get-recurring-update', [], undefined, false],
    ['editRecurringUpdate', 'PUT', '/edit-recurring-update', [{ cron: '* * * * *' }], { cron: '* * * * *' }, true],
    ['updateSchedule', 'PUT', '/update-schedule', [{ force: true }], { force: true }, true],
    ['getScheduleData', 'GET', '/get-schedule-data', [], undefined, false],
    ['getEventLogData', 'PUT', '/get-event-log-data', [{ page: 0 }], { page: 0 }, true],
    ['clearEventLogData', 'GET', '/clear-event-log-data', [], undefined, false],
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    service = TestBed.inject(SchedulingService);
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

  it('masterRefresh/itemsChange/viewportChange/rowLeftChange forward to their outputs', () => {
    let refresh = false;
    let items: unknown[] = [];
    let viewport: unknown[] = [];
    let rowLeft: unknown[] = [];
    service.onMasterRefresh.subscribe(() => { refresh = true; });
    service.onItemsChange.subscribe((value) => items.push(value));
    service.onViewPortChange.subscribe((value) => viewport.push(value));
    service.onRowLeftStyleChange.subscribe((value) => rowLeft.push(value));

    service.masterRefresh();
    service.itemsChange('i');
    service.viewportChange('v');
    service.rowLeftChange('r');

    expect(refresh).toBeTrue();
    expect(items).toEqual(['i']);
    expect(viewport).toEqual(['v']);
    expect(rowLeft).toEqual(['r']);
  });
});
