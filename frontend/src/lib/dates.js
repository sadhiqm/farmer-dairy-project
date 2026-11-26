// Calendar dates (YYYY-MM-DD) in the user's LOCAL time zone.
//
// Never build a calendar date with `date.toISOString().slice(0, 10)`: toISOString() is UTC, so in
// India (UTC+05:30) it returns *yesterday* between midnight and 05:30, and a local "1st of the
// month" becomes the last day of the previous month. Everything here uses the local
// getFullYear/getMonth/getDate accessors instead.

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const pad2 = (n) => String(n).padStart(2, '0');

// Local calendar date of a Date object as YYYY-MM-DD.
export function toISODate(date) {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

// Today's local calendar date. `now` is injectable for tests.
export function todayISO(now = new Date()) {
  return toISODate(now);
}

export function isISODate(value) {
  const m = ISO_DATE_RE.exec(value || '');
  if (!m) return false;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return toISODate(d) === value; // rejects 2026-02-31 and friends
}

// YYYY-MM-DD -> Date at local midnight (null when the string is not a valid date).
export function parseISODate(iso) {
  if (!isISODate(iso)) return null;
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

// Calendar arithmetic on YYYY-MM-DD strings (month/year roll-over handled by Date).
export function addDaysISO(iso, n) {
  const d = parseISODate(iso);
  if (!d) return '';
  return toISODate(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n));
}

// Whole calendar days from `fromIso` to `toIso` (positive when toIso is later).
export function daysBetweenISO(fromIso, toIso) {
  const a = parseISODate(fromIso);
  const b = parseISODate(toIso);
  if (!a || !b) return NaN;
  // Compare as UTC midnights so a DST change can never produce a fractional day.
  const utc = (d) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((utc(b) - utc(a)) / 86400000);
}

// First and last day of a month relative to `now` (0 = this month, -1 = last month, ...).
// The end never goes past today, so "this month" ends today.
export function monthRange(offsetMonths = 0, now = new Date()) {
  const y = now.getFullYear();
  const m = now.getMonth() + offsetMonths;
  const start = toISODate(new Date(y, m, 1));
  const lastDay = toISODate(new Date(y, m + 1, 0));
  const today = toISODate(now);
  return { start, end: lastDay < today ? lastDay : today };
}
