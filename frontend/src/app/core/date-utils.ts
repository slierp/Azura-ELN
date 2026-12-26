/**
 * Pure date/serialisation helpers shared across the app (prompt 04, cluster B).
 *
 * These four functions were duplicated, byte-for-byte equivalent, in
 * `SharedServiceCore`, `ResourcesServiceCore`, `RunsheetsServiceCore` and
 * `SchedulingServiceCore`. They have no dependencies on Angular or on any
 * service, so they live here as plain functions and consumers import them
 * directly. See `date-utils.spec.ts` for the week-days bitmask round-trip.
 */

/**
 * Convert a UTC datetime string (`%Y-%m-%dT%H:%M`, seconds omitted by the
 * backend) into a localized `%d/%m/%y %H:%M`-style string for the given
 * locale/timezone. Empty input yields an empty string.
 */
export function convertAndFormatFromUTCDateTime(date: string, locale: string, timezone: string): string {
  if (!date) { return ''; }
  const localDate = new Date(date + ':00.000Z');
  return localDate.toLocaleString(locale, { timeZone: timezone, day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
}

/**
 * Convert a UTC datetime string (`%Y-%m-%dT%H:%M`) into a localized date-only
 * string for the given locale/timezone. Empty input yields an empty string.
 */
export function convertAndFormatFromUTCDateOnly(date: string, locale: string, timezone: string): string {
  if (!date) { return ''; }
  const localDate = new Date(date + ':00.000Z'); // format should be "%Y-%m-%dT%H:%M"
  return localDate.toLocaleString(locale, { timeZone: timezone, day: '2-digit', month: '2-digit', year: '2-digit' });
}

/**
 * Convert a boolean array to the integer its bits represent (most significant
 * bit first — the encoding used for `week_days` masks).
 *
 * 53-bit limit applies; do not use bitwise operators here due to the 32-bit limit.
 */
export function boolArrayToInt(boolArray: boolean[]): number {
  if (!boolArray.length) { return 0; }
  const bitArray: number[] = boolArray.map(element => +element);
  const result: number = parseInt(bitArray.toString().replace(/,/g, ''), 2);
  return +result;
}

/**
 * Convert an integer back into its boolean bit array (most significant bit
 * first), the inverse of `boolArrayToInt`.
 */
export function intToBoolArray(int: number | null | undefined): boolean[] {
  // `null`/`undefined` means "never set" on the wire (e.g. a tool whose
  // `availability_set` is false ships `week_days: null`) - treat it like 0 so
  // pages render the unset state instead of crashing. Found by the live e2e
  // suite on /facilities/equipment/. (fixtures TOOLA), prompt 12.
  if (int === null || int === undefined) { int = 0; }
  return int.toString(2).split('').map(x => x === '1');
}