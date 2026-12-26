import { ComponentFixture, TestBed } from '@angular/core/testing';
import dayjs from 'dayjs';

import { GanttChartComponent } from './gantt-chart.component';
import { SchedulingService } from '../scheduling.service';
import type { Header, HeaderDetails } from '../models/gantt-chart.model';

describe('GanttChartComponent headers (B13 DST-aware)', () => {
  let component: GanttChartComponent;
  let fixture: ComponentFixture<GanttChartComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [GanttChartComponent],
      providers: [
        // changePeriod() pushes the viewport to sibling components through the
        // service; the header arithmetic itself needs no backend.
        { provide: SchedulingService, useValue: { viewportChange: () => {} } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(GanttChartComponent);
    component = fixture.componentInstance;
  });

  afterEach(() => fixture.destroy()); // stops the master-loop interval

  const names = (row: Header) => row.headerDetails.map(c => c.name);
  const spanSum = (row: Header) =>
    row.headerDetails.reduce((sum: number, c: HeaderDetails) => sum + c.spanMinutes, 0);

  // First calendar day whose *real* length differs from 24 hours in the
  // browser's local timezone (DST changeover); null when the timezone has no
  // DST at all, so the DST specs can pending() themselves portably.
  function findDstDay(): dayjs.Dayjs | null {
    let d = dayjs('2026-01-01').startOf('day');
    for (let i = 0; i < 731; i++) {
      if (d.add(1, 'day').diff(d, 'minutes') !== 1440) return d;
      d = d.add(1, 'day');
    }
    return null;
  }

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('gives exactly one day column per calendar day in the two-week view', () => {
    component.viewport.start = dayjs('2026-06-01').startOf('day'); // DST-free window
    component.changePeriod(component.periods[3]); // 2 weeks

    const dayRow = component.headers[1];
    expect(dayRow.headerDetails.length).toBe(14);
    expect(new Set(names(dayRow)).size).toBe(14);
    // viewport.end = endOf('day') is 1 ms short of midnight, so the *last*
    // slice truncates to 1439 minutes; everything else is a full 24 hours
    dayRow.headerDetails.forEach((c, idx) => expect(c.spanMinutes).toBe(idx === 13 ? 1439 : 1440));

    // both header rows span exactly the viewport the items are placed on
    expect(spanSum(dayRow)).toBe(component.viewport.currentPeriodMinuteDiff);
    expect(spanSum(component.headers[0])).toBe(component.viewport.currentPeriodMinuteDiff);
  });

  it('handles leap day as an ordinary calendar column and month slice', () => {
    // 14-day window straddling 29 Feb 2024 (leap) -> 1 Mar, crossing the
    // month boundary: February's slice must contain all four of 26–29 Feb
    const start = dayjs('2024-02-26').startOf('day');
    component.viewport.start = start;
    component.changePeriod(component.periods[3]); // 2 weeks

    const dayRow = component.headers[1];
    expect(dayRow.headerDetails.length).toBe(14);
    expect(names(dayRow)).toContain(dayjs('2024-02-29').locale('en-GB').format('DD ddd'));
    // 29 Feb is a regular day of exactly its real length (no TZ has a DST
    // changeover in February; the *last* cell is endOf('day')-truncated)
    dayRow.headerDetails.forEach((c, idx) => {
      const d = start.add(idx, 'days');
      const real = d.add(1, 'day').diff(d, 'minutes');
      expect(c.spanMinutes).toBe(idx === 13 ? real - 1 : real);
    });

    // month row: February keeps its real 29-day length, no clamping/omission
    const febCell = component.headers[0].headerDetails[0];
    expect(febCell.name).toBe(dayjs('2024-02-26').locale('en-GB').format('MMM YYYY'));
    expect(febCell.spanMinutes).toBe(4 * 1440); // 26, 27, 28 and 29 Feb
    expect(spanSum(component.headers[0])).toBe(component.viewport.currentPeriodMinuteDiff);
    expect(spanSum(dayRow)).toBe(component.viewport.currentPeriodMinuteDiff);
  });

  it('renders one hour column per real hour on a DST day in the 1-day view', () => {
    const dstDay = findDstDay();
    if (!dstDay) return pending('browser timezone has no DST changeover in the scan window');

    component.viewport.businesshours = false;
    component.viewport.day_all = true;
    component.viewport.start = dstDay.startOf('day');
    component.changePeriod(component.periods[0]); // 1 day

    const realMinutes = dstDay.add(1, 'day').diff(dstDay, 'minutes'); // 1380 or 1500
    expect(realMinutes).not.toBe(1440);
    expect(component.viewport.currentPeriodMinuteDiff).toBe(realMinutes);
    // one column per real hour — the repeated (or skipped) wall-clock hour included
    expect(component.headers[1].headerDetails.length).toBe(realMinutes / 60);
    // the day header above it: exactly one column, as wide as the day really is
    expect(component.headers[0].headerDetails.length).toBe(1);
    expect(component.headers[0].headerDetails[0].spanMinutes).toBe(realMinutes);
  });

  it('keeps two-week headers aligned with the real-minutes axis over a DST changeover', () => {
    const dstDay = findDstDay();
    if (!dstDay) return pending('browser timezone has no DST changeover in the scan window');

    // 14-day window straddling the changeover (3 days before it)
    const start = dstDay.subtract(3, 'days').startOf('day');
    component.viewport.start = start;
    component.changePeriod(component.periods[3]); // 2 weeks

    const dayRow = component.headers[1];
    // old bug: the 25-hour day produced two columns and shifted every later
    // label; there must be exactly one cell per day and all labels distinct
    expect(dayRow.headerDetails.length).toBe(14);
    expect(new Set(names(dayRow)).size).toBe(14);

    // the changeover day cell spans exactly its real 23/25 hours
    const realMinutes = dstDay.add(1, 'day').diff(dstDay, 'minutes');
    const changeoverCell = dayRow.headerDetails.find(
      c => c.name === dstDay.locale('en-GB').format('DD ddd'));
    expect(changeoverCell).toBeDefined();
    expect(changeoverCell!.spanMinutes).toBe(realMinutes);

    // walking the cells, every cell starts exactly on its calendar day: the
    // header boundaries coincide with midnight on the axis the items use
    let cum = 0;
    for (const cell of dayRow.headerDetails) {
      const t = start.add(cum + 1, 'minutes');
      expect(t.locale('en-GB').format('DD ddd')).toBe(cell.name);
      cum += cell.spanMinutes;
    }
    expect(cum).toBe(component.viewport.currentPeriodMinuteDiff);
    expect(spanSum(component.headers[0])).toBe(component.viewport.currentPeriodMinuteDiff);
  });
});
