import { boolArrayToInt, convertAndFormatFromUTCDateOnly, convertAndFormatFromUTCDateTime, intToBoolArray } from './date-utils';

describe('date-utils', () => {

  describe('week-days bitmask round-trip (boolArrayToInt / intToBoolArray)', () => {

    it('converts a full week (127) to seven true bits and back', () => {
      const bits = intToBoolArray(127);
      expect(bits).toEqual([true, true, true, true, true, true, true]);
      expect(boolArrayToInt(bits)).toBe(127);
    });

    it('round-trips every value a 7-bit mask can take', () => {
      for (let mask = 0; mask < 128; mask++) {
        expect(boolArrayToInt(intToBoolArray(mask))).toBe(mask);
      }
    });

    it('round-trips wider masks up to the 53-bit safe limit', () => {
      // 0x1FFFFFFFFFFFFF is the largest safe integer; use a 20-bit mask.
      const mask = 0xfffff; // 1048575
      expect(boolArrayToInt(intToBoolArray(mask))).toBe(mask);
    });

    it('handles the empty array (no bits set)', () => {
      expect(boolArrayToInt([])).toBe(0);
    });

    it('decodes single days: Monday-only mask is bit 6 in MSB-first order', () => {
      // Backend week_days values are MSB-first; 0b1000000 = 64 is the classic
      // "first day only" mask.
      expect(intToBoolArray(64)).toEqual([true, false, false, false, false, false, false]);
      expect(boolArrayToInt([true, false, false, false, false, false, false])).toBe(64);
    });

    it('treats falsy bits as 0', () => {
      expect(boolArrayToInt([false, true, false])).toBe(2);
    });

    it('treats a null/undefined mask as unset (0) instead of crashing', () => {
      // The backend sends week_days/runsheet_access as null when never set
      // (tool with availability_set=false). The live e2e suite caught the
      // crash on /facilities/equipment/. - prompt 12.
      expect(intToBoolArray(null)).toEqual(intToBoolArray(0));
      expect(intToBoolArray(undefined)).toEqual(intToBoolArray(0));
      expect(intToBoolArray(null)).toEqual([false]);
    });
  });

  describe('convertAndFormatFromUTCDateTime / convertAndFormatFromUTCDateOnly', () => {

    const date = '2024-03-15T14:30';

    it('formats a UTC datetime in a fixed timezone', () => {
      // 14:30 UTC in Amsterdam (UTC+1 in March after the DST switch on 31 Mar?
      // 2024-03-15 is before the switch, so CET = UTC+1).
      const out = convertAndFormatFromUTCDateTime(date, 'en-GB', 'Europe/Amsterdam');
      expect(out).toContain('15');
      expect(out).toContain('03');
      expect(out).toContain('24');
      expect(out).toContain('15:30'); // 14:30 UTC -> 15:30 CET
    });

    it('formats the same instant in another timezone', () => {
      const out = convertAndFormatFromUTCDateTime(date, 'en-GB', 'America/New_York');
      expect(out).toContain('10:30'); // 14:30 UTC -> 10:30 EST
    });

    it('date-only output omits the time', () => {
      const out = convertAndFormatFromUTCDateOnly(date, 'en-GB', 'Europe/Amsterdam');
      expect(out).not.toContain(':');
      expect(out).toContain('15');
    });

    it('returns an empty string for empty input', () => {
      expect(convertAndFormatFromUTCDateTime('', 'en-GB', 'Europe/Amsterdam')).toBe('');
      expect(convertAndFormatFromUTCDateOnly('', 'en-GB', 'Europe/Amsterdam')).toBe('');
    });
  });
});