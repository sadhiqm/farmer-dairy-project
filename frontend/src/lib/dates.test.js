import { describe, it, expect, vi, beforeAll, afterAll, afterEach } from 'vitest';
import {
  toISODate, todayISO, isISODate, parseISODate, addDaysISO, daysBetweenISO, monthRange,
} from './dates';

describe('local calendar dates', () => {
  it('formats local dates as YYYY-MM-DD', () => {
    expect(toISODate(new Date(2026, 1, 3))).toBe('2026-02-03');
    expect(toISODate(new Date(2026, 11, 31, 23, 59))).toBe('2026-12-31');
  });

  it('validates and parses YYYY-MM-DD', () => {
    expect(isISODate('2026-11-21')).toBe(true);
    expect(isISODate('2026-02-31')).toBe(false);
    expect(isISODate('21/11/2026')).toBe(false);
    expect(isISODate('')).toBe(false);
    expect(parseISODate('2026-11-21').getDate()).toBe(21);
    expect(parseISODate('nope')).toBeNull();
  });

  it('adds days across month and year boundaries', () => {
    expect(addDaysISO('2026-11-21', -365)).toBe('2025-11-21');
    expect(addDaysISO('2026-03-01', -1)).toBe('2026-02-28');
    expect(addDaysISO('2026-12-31', 1)).toBe('2027-01-01');
    expect(addDaysISO('bad', 1)).toBe('');
  });

  it('counts whole days between dates', () => {
    expect(daysBetweenISO('2026-11-17', '2026-11-21')).toBe(4);
    expect(daysBetweenISO('2026-11-21', '2026-11-21')).toBe(0);
    expect(daysBetweenISO('2025-11-21', '2026-11-21')).toBe(365);
  });

  it('builds month ranges that end today for the current month', () => {
    const now = new Date(2026, 0, 15, 10, 0);
    expect(monthRange(0, now)).toEqual({ start: '2026-01-01', end: '2026-01-15' });
    expect(monthRange(-1, now)).toEqual({ start: '2025-12-01', end: '2025-12-31' });
    expect(monthRange(-2, new Date(2026, 2, 31))).toEqual({ start: '2026-01-01', end: '2026-01-31' });
  });
});

// Regression: before 05:30 IST, toISOString() is still "yesterday" in UTC.
describe('in India Standard Time (UTC+05:30), shortly after midnight', () => {
  const env = globalThis.process.env; // Node: changing TZ at runtime switches the local time zone
  const originalTZ = env.TZ;
  beforeAll(() => { env.TZ = 'Asia/Kolkata'; });
  afterAll(() => { if (originalTZ === undefined) delete env.TZ; else env.TZ = originalTZ; });
  afterEach(() => { vi.useRealTimers(); });

  it('today and the month range use the local date, not the UTC one', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-30T19:00:00Z')); // 00:30 IST on 1 December 2026
    expect(new Date().toISOString().slice(0, 10)).toBe('2026-11-30'); // the old, wrong answer
    expect(todayISO()).toBe('2026-12-01');
    expect(monthRange(0)).toEqual({ start: '2026-12-01', end: '2026-12-01' });
    expect(monthRange(-1)).toEqual({ start: '2026-11-01', end: '2026-11-30' });
    expect(addDaysISO(todayISO(), -365)).toBe('2025-12-01');
  });
});
