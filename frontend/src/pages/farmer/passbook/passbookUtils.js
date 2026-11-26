import { addDaysISO, monthRange, todayISO } from '../../../lib/dates';

// Statement period for a passbook preset, in LOCAL calendar dates (the same range is used for
// the on-screen list and the PDF statement).
export function passbookPeriod(filter, customStart = '', customEnd = '', now = new Date()) {
  const today = todayISO(now);
  switch (filter) {
    case 'prev_month':
      return monthRange(-1, now);
    case 'week': // last 7 calendar days including today
      return { start: addDaysISO(today, -6), end: today };
    case 'custom':
      return { start: customStart || customEnd || today, end: customEnd || today };
    case 'this_month':
    default:
      return monthRange(0, now);
  }
}
