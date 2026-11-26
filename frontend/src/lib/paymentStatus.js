// Settlement payment workflow, shared by the admin Payments page and the farmer passbook.
// Mirrors SETTLEMENT_TRANSITIONS in backend/app/routers/payments.py (the server enforces it;
// this module only drives the UI and gives instant validation feedback).
import { todayISO } from './dates';

export const STATUS_META = {
  approved: { label: 'Pending payment', labelKn: 'ಪಾವತಿ ಬಾಕಿ', bg: '#FEF3C7', color: '#92400E', border: '#FCD34D' },
  on_hold: { label: 'On hold', labelKn: 'ತಡೆಹಿಡಿಯಲಾಗಿದೆ', bg: '#E0E7FF', color: '#3730A3', border: '#A5B4FC' },
  failed: { label: 'Payment failed', labelKn: 'ಪಾವತಿ ವಿಫಲ', bg: '#FEE2E2', color: '#991B1B', border: '#FCA5A5' },
  completed: { label: 'Paid', labelKn: 'ಪಾವತಿಯಾಗಿದೆ', bg: '#D1FAE5', color: '#065F46', border: '#6EE7B7' },
  cancelled: { label: 'Cancelled', labelKn: 'ರದ್ದುಗೊಂಡಿದೆ', bg: '#F3F4F6', color: '#4B5563', border: '#D1D5DB' },
};

export const STATUS_ORDER = ['approved', 'on_hold', 'failed', 'completed', 'cancelled'];

export const TRANSITIONS = {
  approved: ['completed', 'on_hold', 'failed', 'cancelled'],
  on_hold: ['approved', 'completed', 'cancelled'],
  failed: ['approved', 'completed', 'cancelled'],
  completed: [],
  cancelled: [],
};

// Wording for the "Change status" dropdown, depending on where the settlement is now.
export function actionLabel(from, to) {
  if (to === 'approved') return from === 'failed' ? 'Retry payment' : 'Resume payment';
  return {
    completed: 'Mark as Paid',
    on_hold: 'Put on hold',
    failed: 'Mark payment failed',
    cancelled: 'Cancel bill',
  }[to] || to;
}

export const PAYMENT_MODES = ['Direct Deposit', 'NEFT / RTGS', 'UPI', 'Cheque', 'Cash Settlement'];

export const QUICK_REASONS = {
  on_hold: ['Bank account / IFSC details missing or incorrect', 'Farmer raised a dispute on quantity or quality', 'Awaiting KYC / Aadhaar seeding at bank'],
  failed: ['NEFT returned by bank', 'Beneficiary account closed or frozen', 'UPI transfer declined'],
  cancelled: ['Wrong billing period selected', 'Duplicate bill generated', 'Milk records need correction before billing'],
};

// What the admin is told will happen, shown in the confirmation dialog.
export function consequences(target, settlement) {
  const name = settlement?.farmer_name || 'The farmer';
  switch (target) {
    case 'completed':
      return [
        'All milk records in this bill will be marked Settled in the farmer passbook.',
        `${name} gets a "Payment Settled" notification with the reference number.`,
        'A paid settlement is final and cannot be changed afterwards.',
      ];
    case 'on_hold':
      return [
        'The milk records stay on this bill. You can resume, pay or cancel it later.',
        `${name} is told the payment is on hold, with your reason.`,
      ];
    case 'failed':
      return [
        'The milk records stay on this bill so the payment can be retried.',
        `${name} is told the payment failed, with your reason.`,
      ];
    case 'cancelled':
      return [
        'The milk records are released back to Pending and can be included in a new bill.',
        `${name} is told the bill was cancelled, with your reason.`,
        'A cancelled bill is final and cannot be reopened.',
      ];
    case 'approved':
      return [`The bill goes back to Pending payment and ${name} is told the payment is being processed again.`];
    default:
      return [];
  }
}

export function isCash(mode) {
  return /cash/i.test(mode || '');
}

// Returns an error message, or '' when the form can be submitted. Same rules as the server.
export function validateStatusChange(target, form, settlement) {
  const note = (form.note || '').trim();
  if (['on_hold', 'failed', 'cancelled'].includes(target) && note.length < 5) {
    return 'Please give a reason (at least 5 characters).';
  }
  if (target === 'completed') {
    if (!form.paymentMode) return 'Choose the payment mode.';
    if (!isCash(form.paymentMode) && (form.referenceNo || '').trim().length < 4) {
      return 'Enter the bank transaction / UTR reference number.';
    }
    if (!form.paymentDate) return 'Enter the payment date.';
    if (form.paymentDate > todayISO()) return 'Payment date cannot be in the future.';
    if (settlement && form.paymentDate < settlement.period_start) return 'Payment date cannot be before the billing period starts.';
    const paid = Number(form.paidAmount);
    if (!Number.isFinite(paid) || paid <= 0) return 'Paid amount must be greater than zero.';
    if (settlement && paid > settlement.approved_amount + 0.005) return 'Paid amount cannot exceed the approved amount.';
    if (settlement && paid < settlement.approved_amount - 0.005 && !note) return 'Paid amount is less than approved: add a note explaining the short payment.';
  }
  if (!form.confirmed) return 'Tick the confirmation box to continue.';
  return '';
}

// Payload for PUT /api/payments/{id}
export function buildStatusPayload(target, form) {
  const payload = { status: target };
  const note = (form.note || '').trim();
  if (note) payload.note = note;
  if (target === 'completed') {
    payload.payment_mode = form.paymentMode;
    payload.payment_date = form.paymentDate;
    payload.paid_amount = Number(form.paidAmount);
    const ref = (form.referenceNo || '').trim();
    if (ref) payload.reference_no = ref;
  }
  return payload;
}

// What a bill is worth in the totals: the amount actually paid for a paid bill, the approved
// amount for an open one, and nothing for a cancelled one (its milk goes back to Pending).
export function settlementAmount(s) {
  if (s.status === 'cancelled') return 0;
  return Number((s.status === 'completed' ? s.paid_amount : s.approved_amount) || 0);
}

// Count and amount per status, for the filter bar. Amounts are summed in paise (no float drift).
export function summarizeSettlements(settlements) {
  const paise = { all: 0 };
  const out = { all: { count: settlements.length, amount: 0 } };
  STATUS_ORDER.forEach((s) => { out[s] = { count: 0, amount: 0 }; paise[s] = 0; });
  for (const s of settlements) {
    const bucket = out[s.status] || (out[s.status] = { count: 0, amount: 0 });
    bucket.count += 1;
    const status = s.status;
    const own = Math.round(Number((status === 'completed' ? s.paid_amount : s.approved_amount) || 0) * 100);
    paise[status] = (paise[status] || 0) + own; // the Cancelled tab still shows what was cancelled
    paise.all += Math.round(settlementAmount(s) * 100);
  }
  Object.keys(paise).forEach((k) => { out[k].amount = paise[k] / 100; });
  return out;
}

// Amount shown next to a farmer in the "Generate bill" picker. `unbilled_amount` = pending milk
// not yet on any bill. Older APIs only send `pending_payout`, which also includes billed-but-unpaid
// milk, so that fallback is labelled "unpaid" rather than "unbilled".
export function billingInfo(farmer) {
  const hasUnbilled = typeof farmer.unbilled_amount === 'number';
  const amount = Number((hasUnbilled ? farmer.unbilled_amount : farmer.pending_payout) || 0);
  return { amount, label: hasUnbilled ? 'unbilled' : 'unpaid' };
}

// Farmers that can be billed: active ones, plus deactivated ones that still have an amount to bill.
export function billableFarmers(farmers) {
  return farmers.filter((f) => f.is_active !== false || billingInfo(f).amount > 0.005);
}

// Deductions / short payments, when the server reports them (passbook summary, report rows/totals).
// The field name is not final yet, so only a numeric `total_deductions` or `deductions` is
// recognised; otherwise null, and the UI hides the deductions figure.
export function deductionAmount(source) {
  if (!source) return null;
  for (const key of ['total_deductions', 'deductions']) {
    const v = source[key];
    if (typeof v === 'number' && Number.isFinite(v)) return v;
  }
  return null;
}

export function formatINR(value) {
  return `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
