// Date-range presets, validation and number formatting shared by the admin report components.

export const MAX_RANGE_DAYS = 366; // must match MAX_REPORT_DAYS in backend/app/routers/reports.py

export const PRESETS = [
  { id: 'this_month', label: 'This month' },
  { id: 'last_month', label: 'Last month' },
  { id: 'last_7', label: 'Last 7 days' },
  { id: 'custom', label: 'Custom' },
];

// Local calendar dates live in one shared module (toISOString() is UTC and can return yesterday in IST).
import { toISODate, addDaysISO, monthRange } from '../../../lib/dates';

export { toISODate };

export function presetRange(id, today = new Date()) {
  switch (id) {
    case 'last_month':
      return monthRange(-1, today);
    case 'last_7': {
      const end = toISODate(today);
      return { start: addDaysISO(end, -6), end };
    }
    case 'this_month':
    default:
      return monthRange(0, today);
  }
}

export function rangeError(start, end) {
  if (!start || !end) return 'Choose both a start date and an end date.';
  if (start > end) return 'Start date cannot be after end date.';
  const days = Math.round((Date.parse(end) - Date.parse(start)) / 86400000) + 1;
  if (days > MAX_RANGE_DAYS) return `Choose a period of at most ${MAX_RANGE_DAYS} days.`;
  return '';
}

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : Number(v) || 0);

export function formatMoney(v) {
  return `₹${num(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatLitres(v) {
  return `${num(v).toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} L`;
}

export function formatPct(v) {
  return v === null || v === undefined ? '—' : `${num(v).toFixed(2)}%`;
}

export function formatDate(iso, withWeekday = false) {
  if (!iso) return '—';
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-IN', {
    ...(withWeekday ? { weekday: 'short' } : {}), day: 'numeric', month: 'short', year: 'numeric',
  });
}

// Sum money in whole paise so a filtered totals row never shows float drift (0.1 + 0.2).
export function sumMoney(rows, key) {
  return rows.reduce((acc, r) => acc + Math.round(num(r[key]) * 100), 0) / 100;
}

export function sumNumber(rows, key) {
  return rows.reduce((acc, r) => acc + num(r[key]), 0);
}

// Shared table cell styles (matches the ledger tables on the other admin pages).
export const th = { padding: '0.75rem', whiteSpace: 'nowrap' };
export const thNum = { ...th, textAlign: 'right' };
export const td = { padding: '0.75rem' };
export const tdNum = { ...td, textAlign: 'right', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' };
export const headRow = { borderBottom: '2px solid var(--border)', textAlign: 'left', color: 'var(--text-muted)' };
export const bodyRow = { borderBottom: '1px solid var(--border)' };
export const totalsRow = { borderTop: '2px solid var(--primary)', backgroundColor: 'var(--primary-light)', fontWeight: 800, color: 'var(--primary)' };
