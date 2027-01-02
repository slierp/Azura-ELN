import {
  buildDateTimeModel, dateDisplayPattern, dayLabel, firstDayOfWeekIndex, formatDateParts,
  formatTimeMinutes, monthGrid, monthLabel, parseDateText, parseDateTimeModel,
  parseDateTimeText, parseTimeText, shiftDateTime, timeMinutesToModel, weekdayLabels,
} from './locale-datetime';

/** CLDR puts a narrow no-break space before AM/PM; compare with plain spaces. */
const squeeze = (value: string): string => value.replace(/[\u00a0\u202f\u2009]/g, ' ');

describe('locale-datetime', () => {
  describe('parseTimeText', () => {
    it('accepts the 24h, dotted, compact and seconds spellings', () => {
      expect(parseTimeText('14:30')).toBe(14 * 60 + 30);
      expect(parseTimeText('14.30')).toBe(14 * 60 + 30);
      expect(parseTimeText('1430')).toBe(14 * 60 + 30);
      expect(parseTimeText('9:05')).toBe(9 * 60 + 5);
      expect(parseTimeText('9')).toBe(9 * 60);
      expect(parseTimeText('14:30:15')).toBe(14 * 60 + 30);
    });

    it('accepts the 12h spellings a US-format user would type', () => {
      expect(parseTimeText('2:30 PM')).toBe(14 * 60 + 30);
      expect(parseTimeText('2:30pm')).toBe(14 * 60 + 30);
      expect(parseTimeText('2 p.m.')).toBe(14 * 60);
      expect(parseTimeText('12am')).toBe(0);
      expect(parseTimeText('12pm')).toBe(12 * 60);
      expect(parseTimeText('12:00 AM')).toBe(0);
    });

    it('rejects anything that is not a time', () => {
      expect(parseTimeText('')).toBeNull();
      expect(parseTimeText('   ')).toBeNull();
      expect(parseTimeText(null)).toBeNull();
      expect(parseTimeText('25:00')).toBeNull();
      expect(parseTimeText('14:60')).toBeNull();
      expect(parseTimeText('13 pm')).toBeNull();
      expect(parseTimeText('tomorrow')).toBeNull();
    });
  });

  it('round-trips minutes through the HH:mm model', () => {
    expect(timeMinutesToModel(14 * 60 + 30)).toBe('14:30');
    expect(timeMinutesToModel(0)).toBe('00:00');
    expect(parseTimeText(timeMinutesToModel(23 * 60 + 59))).toBe(23 * 60 + 59);
  });

  describe('formatTimeMinutes', () => {
    it('follows the Global settings locale: 24h for en-GB, AM/PM for en-US', () => {
      expect(formatTimeMinutes(14 * 60 + 30, 'en-GB')).toBe('14:30');
      expect(squeeze(formatTimeMinutes(14 * 60 + 30, 'en-US'))).toBe('02:30 PM');
      expect(squeeze(formatTimeMinutes(0, 'en-US'))).toBe('12:00 AM');
    });

    it('falls back to 24h instead of throwing on a malformed locale tag', () => {
      expect(formatTimeMinutes(14 * 60 + 30, 'not a locale!!')).toBe('14:30');
    });
  });

  describe('dates', () => {
    it('derives the field order from the locale', () => {
      expect(dateDisplayPattern('en-GB').order).toBe('dmy');
      expect(dateDisplayPattern('en-US').order).toBe('mdy');
    });

    it('renders a day in the locale order', () => {
      const day = { year: 2026, month: 12, day: 25 };
      expect(formatDateParts(day, 'en-GB')).toBe('25/12/2026');
      expect(formatDateParts(day, 'en-US')).toBe('12/25/2026');
    });

    it('parses back what it rendered, and ISO in both locales', () => {
      expect(parseDateText('25/12/2026', 'en-GB')).toEqual({ year: 2026, month: 12, day: 25 });
      expect(parseDateText('12/25/2026', 'en-US')).toEqual({ year: 2026, month: 12, day: 25 });
      expect(parseDateText('2026-12-25', 'en-US')).toEqual({ year: 2026, month: 12, day: 25 });
      expect(parseDateText('20261225', 'en-GB')).toEqual({ year: 2026, month: 12, day: 25 });
      expect(parseDateText('25/12/26', 'en-GB')).toEqual({ year: 2026, month: 12, day: 25 });
    });

    it('rejects impossible days and mismatched orders', () => {
      expect(parseDateText('31/02/2026', 'en-GB')).toBeNull();
      expect(parseDateText('25/13/2026', 'en-GB')).toBeNull();
      // month 25 does not exist: the en-GB string is not a valid en-US date
      expect(parseDateText('25/12/2026', 'en-US')).toBeNull();
      expect(parseDateText('next tuesday', 'en-GB')).toBeNull();
    });
  });

  describe('parseDateTimeText', () => {
    it('reads locale and ISO spellings alike', () => {
      const expected = { date: { year: 2026, month: 12, day: 25 }, minutes: 14 * 60 + 30 };
      expect(parseDateTimeText('25/12/2026 14:30', 'en-GB')).toEqual(expected);
      expect(parseDateTimeText('12/25/2026 02:30 PM', 'en-US')).toEqual(expected);
      expect(parseDateTimeText('2026-12-25T14:30:00', 'en-US')).toEqual(expected);
    });

    it('keeps the existing clock when only a day is typed', () => {
      const parsed = parseDateTimeText('05/01/2027', 'en-GB', 14 * 60 + 30);
      expect(parsed).toEqual({ date: { year: 2027, month: 1, day: 5 }, minutes: 14 * 60 + 30 });
    });

    it('rejects garbage', () => {
      expect(parseDateTimeText('', 'en-GB')).toBeNull();
      expect(parseDateTimeText('25/12/2026 99:99', 'en-GB')).toBeNull();
      expect(parseDateTimeText('nonsense', 'en-GB')).toBeNull();
    });
  });

  describe('model strings', () => {
    it('parses the datetime-local wire format, with and without seconds', () => {
      expect(parseDateTimeModel('2026-12-25T14:30')).toEqual({ date: { year: 2026, month: 12, day: 25 }, minutes: 870 });
      expect(parseDateTimeModel('2026-12-25T14:30:00')).toEqual({ date: { year: 2026, month: 12, day: 25 }, minutes: 870 });
      expect(parseDateTimeModel('25/12/2026')).toBeNull();
      expect(parseDateTimeModel('')).toBeNull();
    });

    it('builds the model the scheduling services parse', () => {
      expect(buildDateTimeModel({ date: { year: 2026, month: 12, day: 5 }, minutes: 870 })).toBe('2026-12-05T14:30');
    });
  });

  describe('calendar', () => {
    it('starts the week on Monday for en-GB and Sunday for en-US', () => {
      expect(firstDayOfWeekIndex('en-GB')).toBe(1);
      expect(firstDayOfWeekIndex('en-US')).toBe(0);
      expect(weekdayLabels('en-GB', 1)[0]).toBe('Mon');
      expect(weekdayLabels('en-US', 0)[0]).toBe('Sun');
    });

    it('lays out six weeks and keeps only in-month days', () => {
      // 1 December 2026 is a Tuesday: with a Monday start one cell is blank.
      const cells = monthGrid(2026, 12, 1);
      expect(cells.length).toBe(42);
      expect(cells[0]).toBeNull();
      expect(cells[1]).toEqual({ year: 2026, month: 12, day: 1 });
      expect(cells.filter((cell) => cell !== null).length).toBe(31);
    });

    it('labels months and days through Intl, so no new translation unit is needed', () => {
      expect(monthLabel(2026, 12, 'en-GB')).toBe('December 2026');
      expect(dayLabel({ year: 2026, month: 12, day: 25 }, 'en-GB')).toContain('December');
    });
  });

  describe('shiftDateTime', () => {
    it('rolls over day and month boundaries', () => {
      const newYearsEve = { date: { year: 2026, month: 12, day: 31 }, minutes: 23 * 60 };
      expect(shiftDateTime(newYearsEve, 120)).toEqual({ date: { year: 2027, month: 1, day: 1 }, minutes: 60 });
      expect(shiftDateTime(newYearsEve, -120)).toEqual({ date: { year: 2026, month: 12, day: 31 }, minutes: 21 * 60 });
      expect(shiftDateTime({ date: { year: 2026, month: 1, day: 1 }, minutes: 0 }, -1))
        .toEqual({ date: { year: 2025, month: 12, day: 31 }, minutes: 23 * 60 + 59 });
    });
  });
});

