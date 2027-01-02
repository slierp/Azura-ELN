/**
 * Locale-driven date/time text helpers (Global settings → "Date and time
 * format").
 *
 * WHY THIS EXISTS
 * The `locale` global (`en-GB` = 24h D/M/Y, `en-US` = 12h M/D/Y) was applied
 * everywhere the app *renders text itself*, but the forms that let a user
 * *enter* a date or time used the native `<input type="time">` /
 * `datetime-local` controls. Those controls render their clock in the
 * *browser's* language, not the page's: MDN (`input/time`) — "While the
 * control's user interface appearance is based on the browser and operating
 * system, the features are the same. The value is always a 24-hour HH:mm or
 * HH:mm:ss formatted time, with leading zeros, regardless of the UI's input
 * format." Verified against Chrome for Testing 159: the element `lang`
 * attribute, `<html lang>` and even CDP `Emulation.setLocaleOverride('nl-NL')`
 * all keep rendering `02:30 PM` / `12/25/2026`. A page cannot flip the native
 * control's 12h/24h rendering, so `app/ui/time-field` and
 * `app/ui/datetime-field` render the value themselves on top of these helpers.
 *
 * THE MODEL NEVER CHANGES
 * Only the *display* is locale-dependent. Values handed to the form stay the
 * exact strings the services already speak, so no caller had to change: times
 * are `HH:mm[:ss]` (`convertToUTCTime`, `limitTimeInput1hour`, …) and
 * date-times are `YYYY-MM-DDTHH:mm[:ss]` (`convertToUTCDateTime`,
 * `createUTCstring`, `limitTimeInputEarliestCompletion`, …).
 */

/** Calendar day in broken-down form (month is 1-based, like the UI). */
export interface DateParts {
  year: number;
  month: number;
  day: number;
}

/** A day plus minutes since midnight — the app-internal form of a date-time. */
export interface DateTimeParts {
  date: DateParts;
  minutes: number;
}

/** How a locale orders and separates the numeric date fields. */
export interface DateDisplayPattern {
  /** e.g. `'dd/MM/yyyy'` (`en-GB`) or `'MM/dd/yyyy'` (`en-US`). */
  template: string;
  /** Field order, used when parsing what the user typed. */
  order: 'dmy' | 'mdy' | 'ymd';
}

const pad = (value: number): string => value.toString().padStart(2, '0');

/** All whitespace incl. the narrow no-break space CLDR puts before AM/PM. */
const WHITESPACE = /[\s\u00a0\u202f\u2009]+/g;

/** Lower-case, trimmed and whitespace-free, so `2:30 PM` and `2:30pm` match. */
function normalize(raw: string): string {
  return raw.normalize('NFKC').trim().toLowerCase().replace(WHITESPACE, '');
}

/**
 * Minutes since midnight parsed from free text, or `null` when unparseable.
 *
 * Deliberately generous: the native control had a spinner per segment and we
 * now have one text box, so `14:30`, `14.30`, `1430`, `2:30 PM`, `2pm` and
 * `14:30:00` all mean the same thing. Seconds are accepted and dropped — the
 * model is minute-precision everywhere in this app.
 */
export function parseTimeText(raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined) { return null; }

  let text = normalize(String(raw));
  // Drop the dots of a meridiem ("2 p.m." -> "2pm") but keep digit-dot-digit
  // ("14.30"), which Dutch users type instead of a colon.
  text = text.replace(/(?<=\D)\.|\.(?=\D)/g, '');
  if (!text) { return null; }

  let meridiem: 'am' | 'pm' | null = null;
  const long = text.match(/(am|pm)$/);
  if (long) {
    meridiem = long[1] as 'am' | 'pm';
    text = text.slice(0, -2);
  } else {
    const short = text.match(/([ap])$/);
    if (short) {
      meridiem = short[1] === 'p' ? 'pm' : 'am';
      text = text.slice(0, -1);
    }
  }
  if (!text) { return null; }

  // Compact form without any separator: `1430`, `930`.
  if (!meridiem && /^\d{3,4}$/.test(text)) {
    const hour = Number(text.slice(0, -2));
    const minute = Number(text.slice(-2));
    return hour <= 23 && minute <= 59 ? hour * 60 + minute : null;
  }

  const groups = text.split(/[:.,]/).filter((group) => group.length > 0);
  if (!groups.length || groups.length > 3) { return null; }
  if (!groups.every((group) => /^\d{1,2}$/.test(group))) { return null; }

  let hour = Number(groups[0]);
  const minute = groups.length > 1 ? Number(groups[1]) : 0;
  const second = groups.length > 2 ? Number(groups[2]) : 0;
  if (minute > 59 || second > 59) { return null; }

  if (meridiem) {
    if (hour < 1 || hour > 12) { return null; }
    if (meridiem === 'pm' && hour !== 12) { hour += 12; }
    if (meridiem === 'am' && hour === 12) { hour = 0; }
  } else if (hour > 23) {
    return null;
  }

  return hour * 60 + minute;
}

/** `HH:mm` — the model string every scheduling/runsheets helper expects. */
export function timeMinutesToModel(minutes: number): string {
  return `${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`;
}

/** The clock as the *user* reads it: `14:30` for `en-GB`, `02:30 PM` for `en-US`. */
export function formatTimeMinutes(minutes: number, locale: string): string {
  const hour = Math.floor(minutes / 60);
  const minute = minutes % 60;
  try {
    return new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' })
      .format(new Date(2000, 0, 1, hour, minute));
  } catch {
    // A malformed locale tag must never take a form down.
    return `${pad(hour)}:${pad(minute)}`;
  }
}

/**
 * The numeric date order/separators `Intl` uses for `locale`, derived from a
 * sample date (5 Nov 2001 — day, month and year all distinguishable).
 */
export function dateDisplayPattern(locale: string): DateDisplayPattern {
  let template = 'dd/MM/yyyy';
  try {
    const parts = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' })
      .formatToParts(new Date(2001, 10, 5));
    template = parts
      .map((part) => (part.type === 'day' ? 'dd' : part.type === 'month' ? 'MM' : part.type === 'year' ? 'yyyy' : part.value))
      .join('');
  } catch {
    // keep the en-GB default
  }

  const dayIndex = template.indexOf('dd');
  const monthIndex = template.indexOf('MM');
  const order: DateDisplayPattern['order'] = template.indexOf('yyyy') === 0
    ? 'ymd'
    : dayIndex >= 0 && monthIndex >= 0 && dayIndex < monthIndex
      ? 'dmy'
      : 'mdy';

  return { template, order };
}

/** The day as the *user* reads it: `25/12/2026` for `en-GB`, `12/25/2026` for `en-US`. */
export function formatDateParts(date: DateParts, locale: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' })
      .format(new Date(date.year, date.month - 1, date.day));
  } catch {
    return `${pad(date.day)}/${pad(date.month)}/${date.year}`;
  }
}

/** A real calendar day, or `null` for things like 31/02 or a 2-digit year. */
function makeDateParts(year: number, month: number, day: number): DateParts | null {
  if (!Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(day)) { return null; }
  if (year < 100 || year > 9999 || month < 1 || month > 12 || day < 1 || day > 31) { return null; }
  const check = new Date(year, month - 1, day);
  if (check.getFullYear() !== year || check.getMonth() !== month - 1 || check.getDate() !== day) { return null; }
  return { year, month, day };
}

/** Two-digit years follow the POSIX/dayjs rule: 69 -> 2069, 70 -> 1970. */
const expandYear = (year: number): number => (year > 68 ? 1900 + year : 2000 + year);

/**
 * A day parsed from free text, honouring the locale's field order.
 *
 * ISO (`2026-12-25`, `20261225`) is always accepted regardless of locale —
 * that keeps pasted values and automated fills working in either format.
 */
export function parseDateText(raw: string | null | undefined, locale: string): DateParts | null {
  if (raw === null || raw === undefined) { return null; }
  const text = String(raw).trim();
  if (!text) { return null; }

  const iso = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (iso) { return makeDateParts(+iso[1], +iso[2], +iso[3]); }
  if (/^\d{8}$/.test(text)) {
    return makeDateParts(+text.slice(0, 4), +text.slice(4, 6), +text.slice(6, 8));
  }

  const groups = text.split(/[/.\-\s]+/).filter((group) => group.length > 0);
  if (groups.length !== 3 || !groups.every((group) => /^\d{1,4}$/.test(group))) { return null; }

  const [first, second, third] = groups.map(Number);

  // A 4-digit group fixes the year wherever it sits (ISO-style input).
  if (groups[0].length === 4) { return makeDateParts(first, second, third); }
  if (groups[1].length === 4) { return makeDateParts(second, first, third); }

  const year = groups[2].length >= 3 ? third : expandYear(third);
  const dayFirst = dateDisplayPattern(locale).order !== 'mdy';

  return dayFirst ? makeDateParts(year, second, first) : makeDateParts(year, first, second);
}

/**
 * A date-time parsed from free text, or `null` when unparseable.
 *
 * A date without a clock keeps `fallbackMinutes`, so typing `26/12/2026` into
 * `25/12/2026 14:30` changes the day and keeps 14:30.
 */
export function parseDateTimeText(
  raw: string | null | undefined,
  locale: string,
  fallbackMinutes = 0,
): DateTimeParts | null {
  if (raw === null || raw === undefined) { return null; }
  const text = String(raw).trim();
  if (!text) { return null; }

  // `2026-12-25T14:30[:00]` / `2026-12-25 14:30` — the unambiguous form.
  const iso = text.match(/^(\d{4}-\d{1,2}-\d{1,2})[T ](\d{1,2}[:.]\d{1,2}(?::\d{1,2})?\s?[ap.]?m?\.?)$/i);
  if (iso) {
    const date = parseDateText(iso[1], locale);
    const minutes = parseTimeText(iso[2]);
    return date && minutes !== null ? { date, minutes } : null;
  }

  const groups = text.split(/\s+/).filter((group) => group.length > 0);
  if (!groups.length) { return null; }

  const date = parseDateText(groups[0], locale);
  if (!date) { return null; }
  if (groups.length === 1) { return { date, minutes: fallbackMinutes }; }

  const minutes = parseTimeText(groups.slice(1).join(' '));
  return minutes === null ? null : { date, minutes };
}

/** A day-time parsed from the stored model (`YYYY-MM-DDTHH:mm[:ss]`). */
export function parseDateTimeModel(model: string | null | undefined): DateTimeParts | null {
  if (!model) { return null; }
  const match = String(model).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{1,2})(?::(\d{1,2}))?(?::(\d{1,2}))?/);
  if (!match) { return null; }
  const date = makeDateParts(+match[1], +match[2], +match[3]);
  if (!date) { return null; }
  const hour = +match[4];
  const minute = match[5] ? +match[5] : 0;
  if (hour > 23 || minute > 59) { return null; }
  return { date, minutes: hour * 60 + minute };
}

/** `YYYY-MM-DDTHH:mm` — the model `datetime-local` used to produce. */
export function buildDateTimeModel(parts: DateTimeParts): string {
  return `${parts.date.year}-${pad(parts.date.month)}-${pad(parts.date.day)}T${timeMinutesToModel(parts.minutes)}`;
}

/**
 * Index of the locale's first weekday (0 = Sunday), as the calendar grid needs
 * it: Monday for `en-GB`, Sunday for `en-US`.
 *
 * `Intl.Locale.firstDayOfWeek` is still stage 2 and absent from Chrome, hence
 * the tag fallback.
 */
export function firstDayOfWeekIndex(locale: string): number {
  try {
    const value = (new Intl.Locale(locale) as unknown as { firstDayOfWeek?: unknown }).firstDayOfWeek;
    if (typeof value === 'number' && value >= 0 && value <= 6) { return value; }
  } catch {
    // fall through to the tag inspection
  }
  return /(^|-)us($|-)/i.test(locale) ? 0 : 1;
}

/** Localized month title, e.g. `December 2026` — no new translation unit. */
export function monthLabel(year: number, month: number, locale: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' })
      .format(new Date(year, month - 1, 1));
  } catch {
    return `${month}/${year}`;
  }
}

/** Localized short weekday names, starting at `firstDay`. */
export function weekdayLabels(locale: string, firstDay: number): string[] {
  const labels: string[] = [];
  for (let index = 0; index < 7; index++) {
    // 7 January 2024 is a Sunday, so offsetting from it maps 0..6 onto Sun..Sat.
    const day = new Date(2024, 0, 7 + ((firstDay + index) % 7));
    try {
      labels.push(new Intl.DateTimeFormat(locale, { weekday: 'short' }).format(day));
    } catch {
      labels.push(String((firstDay + index) % 7));
    }
  }
  return labels;
}

/** Localized full date — the accessible name of a calendar day cell. */
export function dayLabel(date: DateParts, locale: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
      .format(new Date(date.year, date.month - 1, date.day));
  } catch {
    return `${date.day}/${date.month}/${date.year}`;
  }
}

/**
 * Six weeks of cells covering `year`/`month`, aligned to `firstDay`; cells that
 * fall outside the month are `null` and render as blanks, so every month keeps
 * the same shape.
 */
export function monthGrid(year: number, month: number, firstDay: number): (DateParts | null)[] {
  const leading = (new Date(year, month - 1, 1).getDay() - firstDay + 7) % 7;
  const cells: (DateParts | null)[] = [];
  for (let index = 0; index < 42; index++) {
    const day = new Date(year, month - 1, 1 - leading + index);
    cells.push(
      day.getMonth() === month - 1
        ? { year: day.getFullYear(), month: day.getMonth() + 1, day: day.getDate() }
        : null,
    );
  }
  return cells;
}

/**
 * Shift a date-time by `deltaMinutes` without DST surprises: the arithmetic
 * runs in UTC, so 23:00 + 2h rolls into the next day instead of landing on a
 * local midnight that a changeover skips.
 */
export function shiftDateTime(parts: DateTimeParts, deltaMinutes: number): DateTimeParts {
  const shifted = new Date(
    Date.UTC(parts.date.year, parts.date.month - 1, parts.date.day, 0, parts.minutes + deltaMinutes),
  );
  return {
    date: { year: shifted.getUTCFullYear(), month: shifted.getUTCMonth() + 1, day: shifted.getUTCDate() },
    minutes: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
  };
}

