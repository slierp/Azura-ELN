import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DOCUMENT } from '@angular/core';
import { HttpTestingController } from '@angular/common/http/testing';
import dayjs from 'dayjs';

import { SchedulingMasterComponent, slotCount } from './scheduling-master.component';
import { ScheduleCreation } from '../models/schedule-creation.model';
import { RowElement } from '../models/gantt-chart.model';
import { NotificationService } from '../../core/notification.service';
import { computeBackendUrl } from '../../core/api-client';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

/**
 * Prompt 09 C.4 — representative scheduling screen (was a "should create"
 * stub).
 *
 * Flushes a minimal `/get-schedule-data` payload through the real processing
 * pipeline (`initializeScheduleData` → `createBlockingItems` → row assignment)
 * and pins the error path plus the "destroy stops the refresh loop" rule
 * (prompt 03 B3). Settings are chosen so the blocking pass produces no
 * blocked hours (all week days free, start == end, no business block), which
 * makes the item assertions exact.
 */
describe('SchedulingMasterComponent (smoke — prompt 09)', () => {
  let component: SchedulingMasterComponent;
  let fixture: ComponentFixture<SchedulingMasterComponent>;
  let httpMock: HttpTestingController;
  let notify: NotificationService;
  let base: string;

  const SCHEDULE_DATA = {
    time: '2026-12-25T10:00:00',
    settings: {
      start_time: '00:00',
      end_time: '00:00',
      week_days: 127, // every day free
      schedule_duration: 1,
      business_block: false,
    },
    tools: [{
      id: 1,
      name: 'Mixer',
      specification: '50L',
      area: 'main',
      availability_set: false,
      week_days: 31,
      start_time: '00:00',
      end_time: '00:00',
    }],
    operators: [],
    items: [{
      id: 9,
      user_id: 1,
      header_id: 42,
      code: 7,
      prefix: 'A',
      user_booking: false,
      previous_id: 0,
      name: 'Run',
      object_id: 1, // matches the tool row
      object_type: 0,
      start: '2026-12-25T08:00:00',
      stop: '2026-12-25T09:00:00',
    }],
  };

  /** Resolve the pending GET /get-schedule-data with `data` and re-render. */
  function flushSchedule(data: object = SCHEDULE_DATA): void {
    const req = httpMock.expectOne(`${base}/get-schedule-data`);
    expect(req.request.method).toBe('GET');
    expect(req.request.withCredentials).toBeTrue();
    req.flush(data);
    fixture.detectChanges();
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SchedulingMasterComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    notify = TestBed.inject(NotificationService);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));

    fixture = TestBed.createComponent(SchedulingMasterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires getScheduleData()
  });

  afterEach(() => {
    notify.clear();
    fixture.destroy(); // stops the 10-minute refresh interval (prompt 03 B3)
    httpMock.verify();
  });

  it('should be created', () => {
    flushSchedule(); // settle the init request so afterEach's verify() passes
    expect(component).toBeTruthy();
  });

  it('renders the shell chrome with the view/add/edit tabs', () => {
    flushSchedule(); // settle the init request so afterEach's verify() passes
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.page-shell')).toBeTruthy();
    // The component's own two tab strips (view mode + sort mode), scoped to its
    // .columns row: the child schedule screens render their own `tabs is-toggle`
    // elements, which would inflate an unscoped count.
    const columns = el.querySelector('.columns') as HTMLElement;
    const strips = columns.querySelectorAll('.tabs.is-toggle');
    expect(strips.length).toBe(2);
    expect(strips[0].querySelectorAll('li').length).toBe(3); // view / add / edit
    expect(strips[1].querySelectorAll('li').length).toBe(2); // sort by resources / runsheets
    expect(el.querySelector('app-view-schedule')).toBeTruthy();
  });

  it('processes the schedule payload into rows and items', () => {
    flushSchedule();

    expect(component.api_response).toBeTrue();
    expect(component.tools.length).toBe(1);
    expect(component.operators.length).toBe(0);
    // Tool row + wait row.
    expect(component.row_elements.length).toBe(2);
    expect(component.areas).toContain('main');

    // All days free + start == end → no blocked items; exactly the one scheduled item.
    expect(component.items.length).toBe(1);
    const scheduled = component.items.find((item) => item.id === 9);
    expect(scheduled).toBeTruthy();
    expect(scheduled!.row_id).toBe(0); // matched the tool row by object_id/object_type
  });

  it('notifies the described error and keeps the screen rendered', () => {
    const req = httpMock.expectOne(`${base}/get-schedule-data`);
    req.flush(null, { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();

    expect(component.api_response).toBeTrue();
    const notices = notify.notifications();
    expect(notices.length).toBe(1);
    expect(notices[0].kind).toBe('error');
    expect(notices[0].message).toContain('Could not access data');
  });

  it('stops the refresh loop on destroy (no further polls)', () => {
    flushSchedule();
    fixture.destroy();

    // ngOnDestroy sets stop_refresh_loop and clears the interval, so a manual
    // loop tick must be a no-op — no new request may appear.
    component.refresh_loop();
    httpMock.expectNone(`${base}/get-schedule-data`);
  });
});

/**
 * Post-release follow-up (prompts/03 B13 + a defect found during that review):
 * the 15-minute blocking grid must span the *real* minutes of the schedule
 * range (a daylight-saving day adds/removes 4 slots), and every resource with
 * an availability set must be evaluated from the range start — the slot cursor
 * used to be left at the end of the range, shifting the availability of every
 * resource after the first by one full window.
 */
describe('SchedulingMasterComponent.createBlockingItems (B13 follow-up)', () => {
  let component: SchedulingMasterComponent;
  let fixture: ComponentFixture<SchedulingMasterComponent>;
  let httpMock: HttpTestingController;
  let base: string;

  const MINIMAL_SCHEDULE = {
    time: '2022-11-04T12:00:00',
    settings: {
      start_time: '00:00',
      end_time: '00:00',
      week_days: 127,
      schedule_duration: 1,
      business_block: false,
    },
    tools: [],
    operators: [],
    items: [],
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SchedulingMasterComponent, ...SPEC_IMPORTS],
    }).compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));

    fixture = TestBed.createComponent(SchedulingMasterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires getScheduleData()

    httpMock.expectOne(`${base}/get-schedule-data`).flush(MINIMAL_SCHEDULE);
  });

  afterEach(() => {
    fixture.destroy(); // stops the 10-minute refresh interval (prompt 03 B3)
    httpMock.verify();
  });

  it('slotCount spans the real minutes between start and end (DST-safe)', () => {
    const start = dayjs('2022-10-29T00:00:00');
    expect(slotCount(start, start)).toBe(1);
    // Explicit real-time spans, so the assertions hold in every host timezone:
    // a 25-hour (fall-back) day yields 101 slots, a 23-hour (spring-forward)
    // day 93 — never the fixed 97 the old wall-clock arithmetic produced.
    expect(slotCount(start, start.add(25, 'hours'))).toBe(101);
    expect(slotCount(start, start.add(23, 'hours'))).toBe(93);
    // Day arithmetic agrees with the diff: the grid always covers the viewport.
    const seven = start.add(7, 'days');
    expect(slotCount(start, seven)).toBe(1 + Math.round(seven.diff(start, 'minutes') / 15));
  });

  it('builds aligned grids for every resource over a Friday→Sunday window', () => {
    component.currentTime = dayjs('2022-11-04T12:00:00'); // a Friday
    component.creation_settings = Object.assign(new ScheduleCreation(), {
      week_days: 31, // Mon–Fri
      start_time: '08:00',
      end_time: '18:00',
      business_block: true,
      schedule_duration: 2,
    });
    component.items = [];

    const makeRow = (id: number): any => Object.assign(new RowElement(), {
      id,
      availability_set: true,
      week_days: 31, // Mon–Fri
      start_time: '08:00',
      end_time: '18:00',
    });
    const first = makeRow(10);
    const second = makeRow(11);
    component.row_elements = [first, second];

    component.createBlockingItems();

    const rangeStart = dayjs('2022-11-04T00:00:00');
    const rangeEnd = rangeStart.add(2, 'days');
    expect(first.load.length).toBe(slotCount(rangeStart, rangeEnd));
    expect(second.load.length).toBe(first.load.length);

    // Friday 09:00 (slot 36): weekday inside business hours → not blocked.
    expect(first.load[36]).toBeFalse();
    // Saturday 09:00 (slot 96 + 36): weekend → blocked.
    expect(first.load[96 + 36]).toBeTrue();

    // Identical resources must produce identical grids. Before the rewind fix
    // the second resource was evaluated from Sunday 00:00, so its Friday-style
    // slots all came out blocked.
    expect(second.load).toEqual(first.load);
  });
});

