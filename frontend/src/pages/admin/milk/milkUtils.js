// Pure helpers for the admin milk collection page (entry form, corrections and history).
import { addDaysISO, daysBetweenISO, isISODate, todayISO } from '../../../lib/dates';
import { parseOptionalNumber } from './rateUtils';

// Server bounds (backend MilkCollectionCreate / MilkCollectionCorrection). The server stays
// authoritative: when it answers 422 its message is shown verbatim.
export const MILK_LIMITS = {
  quantity: { min: 0.1, max: 1000 },
  fat: { min: 1, max: 15 },
  snf: { min: 4, max: 15 },
  maxBackdateDays: 365, // date input `min`
  confirmAfterDays: 3, // older entries need an explicit "continue?"
  reasonMin: 3,
  reasonMax: 255,
};

// ---- Farmer picker ---------------------------------------------------------------------------

// Only active members can supply milk (the API refuses deactivated farmers).
export const isActiveFarmer = (f) => f?.is_active === true;

export function filterFarmers(farmers, term) {
  const t = (term || '').toLowerCase().trim();
  if (!t) return farmers;
  return farmers.filter((f) =>
    (f.full_name || '').toLowerCase().includes(t) ||
    (f.farmer_uid || '').toLowerCase().includes(t) ||
    (f.phone || '').includes(t) ||
    (f.village || '').toLowerCase().includes(t)
  );
}

// The farmer that is really selected, as a string id: the current choice while it is still in the
// visible list, otherwise the first visible farmer (exactly what a <select> displays), or '' when
// the list is empty. Using this for both the <select> value and the saved farmer_id guarantees the
// farmer on screen is the farmer the milk is recorded for.
export function resolveSelection(options, selectedId) {
  const current = selectedId === null || selectedId === undefined ? '' : String(selectedId);
  if (current && options.some((f) => String(f.id) === current)) return current;
  return options.length ? String(options[0].id) : '';
}

// ---- Collection date --------------------------------------------------------------------------

export function entryDateBounds(today = todayISO()) {
  return { min: addDaysISO(today, -MILK_LIMITS.maxBackdateDays), max: today };
}

export function collectionDateError(date, today = todayISO()) {
  if (!isISODate(date)) return 'Choose a valid collection date.';
  if (date > today) return 'Collection date cannot be in the future.';
  if (date < entryDateBounds(today).min) return `Collection date can be at most ${MILK_LIMITS.maxBackdateDays} days back.`;
  return '';
}

// Confirmation text for entries more than `confirmAfterDays` back, or null when none is needed.
export function backdateConfirmMessage(date, today = todayISO()) {
  const days = daysBetweenISO(date, today);
  if (!Number.isFinite(days) || days <= MILK_LIMITS.confirmAfterDays) return null;
  return `Saving milk for ${date}, ${days} days ago — continue?`;
}

// ---- Readings ---------------------------------------------------------------------------------

const hasAtMostTwoDecimals = (n) => Math.abs(n * 100 - Math.round(n * 100)) < 1e-6;

// Validates quantity / fat / SNF text against the server bounds. Returns a message or ''.
export function readingsError({ quantity, fat, snf, requireFatSnf = false }) {
  const q = parseOptionalNumber(quantity);
  const { quantity: ql, fat: fl, snf: sl } = MILK_LIMITS;
  if (q === null || q < ql.min) return `Enter the milk quantity in litres (at least ${ql.min} L).`;
  if (q > ql.max) return `Quantity cannot exceed ${ql.max} L in one entry.`;
  if (!hasAtMostTwoDecimals(q)) return 'Quantity can have at most 2 decimals.';

  const f = parseOptionalNumber(fat);
  const s = parseOptionalNumber(snf);
  if (requireFatSnf && f === null) return 'Enter the fat % reading.';
  if (requireFatSnf && s === null) return 'Enter the SNF % reading.';
  if (f !== null && (f < fl.min || f > fl.max)) return `Fat % must be between ${fl.min.toFixed(1)} and ${fl.max.toFixed(1)}.`;
  if (s !== null && (s < sl.min || s > sl.max)) return `SNF % must be between ${sl.min.toFixed(1)} and ${sl.max.toFixed(1)}.`;
  return '';
}

export function reasonError(reason, what = 'this change') {
  const r = (reason || '').trim();
  if (r.length < MILK_LIMITS.reasonMin) return `Give a reason for ${what} (at least ${MILK_LIMITS.reasonMin} characters).`;
  if (r.length > MILK_LIMITS.reasonMax) return `The reason can be at most ${MILK_LIMITS.reasonMax} characters.`;
  return '';
}

// Only a plain duplicate (409 "Duplicate entry: ...") can be overwritten. Other 409s, e.g. the slot
// already holds a billed record, are final and their message is shown as-is.
export function isDuplicateConflict(err) {
  return err?.status === 409 && /^\s*duplicate entry/i.test(err?.message || '');
}

// ---- History ----------------------------------------------------------------------------------

export const HISTORY_PAGE_SIZE = 50;

export const PAYMENT_STATUS_FILTERS = [
  { value: 'all', label: 'All payment status' },
  { value: 'pending', label: 'Pending (not billed)' },
  { value: 'approved', label: 'Billed, awaiting payment' },
  { value: 'settled', label: 'Paid' },
];

// Query params shared by GET /milk and GET /milk/summary so the totals describe exactly the list.
export function historyFilterParams({ search = '', startDate = '', endDate = '', session = 'all', paymentStatus = 'all' }) {
  return {
    search: search.trim() || undefined,
    start_date: startDate || undefined,
    end_date: endDate || undefined,
    session: session !== 'all' ? session : undefined,
    payment_status: paymentStatus !== 'all' ? paymentStatus : undefined,
  };
}

export function isRemovedRecord(rec) {
  return rec?.payment_status === 'void' || rec?.record_status === 'void';
}

export function paymentStatusLabel(rec) {
  if (isRemovedRecord(rec)) return 'Removed';
  return rec?.payment_status || '—';
}
