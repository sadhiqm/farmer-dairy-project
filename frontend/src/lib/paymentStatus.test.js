import { describe, it, expect } from 'vitest';
import {
  TRANSITIONS, actionLabel, validateStatusChange, buildStatusPayload, summarizeSettlements, isCash,
  settlementAmount, formatINR, billingInfo, billableFarmers,
} from './paymentStatus';

const bill = { id: 7, farmer_name: 'Basavaraj', status: 'approved', approved_amount: 1000, paid_amount: 0, period_start: '2026-01-01' };
const base = { note: '', paymentMode: 'NEFT / RTGS', referenceNo: 'UTR12345', paymentDate: '2026-01-20', paidAmount: '1000', confirmed: true };

describe('payment workflow rules (mirror of the server)', () => {
  it('paid and cancelled are final; hold and failed can resume', () => {
    expect(TRANSITIONS.completed).toEqual([]);
    expect(TRANSITIONS.cancelled).toEqual([]);
    expect(TRANSITIONS.on_hold).toContain('approved');
    expect(TRANSITIONS.failed).toContain('approved');
    expect(actionLabel('failed', 'approved')).toBe('Retry payment');
    expect(actionLabel('on_hold', 'approved')).toBe('Resume payment');
    expect(actionLabel('approved', 'completed')).toBe('Mark as Paid');
  });

  it('requires a reason for hold, failed and cancel', () => {
    for (const target of ['on_hold', 'failed', 'cancelled']) {
      expect(validateStatusChange(target, { ...base, note: 'no' }, bill)).toMatch(/reason/);
      expect(validateStatusChange(target, { ...base, note: 'Bank details wrong' }, bill)).toBe('');
    }
  });

  it('marking paid needs a reference (unless cash), a past date and a valid amount', () => {
    expect(validateStatusChange('completed', base, bill)).toBe('');
    expect(validateStatusChange('completed', { ...base, referenceNo: '' }, bill)).toMatch(/reference/);
    expect(validateStatusChange('completed', { ...base, referenceNo: '', paymentMode: 'Cash Settlement' }, bill)).toBe('');
    expect(validateStatusChange('completed', { ...base, paymentDate: '2999-01-01' }, bill)).toMatch(/future/);
    expect(validateStatusChange('completed', { ...base, paymentDate: '2025-12-31' }, bill)).toMatch(/before the billing period/);
    expect(validateStatusChange('completed', { ...base, paidAmount: '1000.50' }, bill)).toMatch(/exceed/);
    expect(validateStatusChange('completed', { ...base, paidAmount: '0' }, bill)).toMatch(/greater than zero/);
    expect(validateStatusChange('completed', { ...base, paidAmount: '900' }, bill)).toMatch(/short payment/);
    expect(validateStatusChange('completed', { ...base, paidAmount: '900', note: 'Feed advance cut' }, bill)).toBe('');
  });

  it('always needs the confirmation tick', () => {
    expect(validateStatusChange('completed', { ...base, confirmed: false }, bill)).toMatch(/confirmation/);
    expect(validateStatusChange('approved', { ...base, confirmed: false }, bill)).toMatch(/confirmation/);
  });

  it('builds the request body the API expects', () => {
    expect(buildStatusPayload('completed', { ...base, referenceNo: ' UTR12345 ' })).toEqual({
      status: 'completed', payment_mode: 'NEFT / RTGS', payment_date: '2026-01-20', paid_amount: 1000, reference_no: 'UTR12345',
    });
    expect(buildStatusPayload('on_hold', { ...base, note: '  IFSC wrong ' })).toEqual({ status: 'on_hold', note: 'IFSC wrong' });
    expect(buildStatusPayload('approved', { ...base, note: '' })).toEqual({ status: 'approved' });
  });

  it('summarises counts and amounts per status', () => {
    const s = summarizeSettlements([
      { status: 'approved', approved_amount: 100, paid_amount: 0 },
      { status: 'completed', approved_amount: 200, paid_amount: 190 },
      { status: 'completed', approved_amount: 50, paid_amount: 50 },
    ]);
    expect(s.all).toEqual({ count: 3, amount: 340 }); // paid bills count what was actually paid
    expect(s.approved).toEqual({ count: 1, amount: 100 });
    expect(s.completed).toEqual({ count: 2, amount: 240 });
    expect(s.failed.count).toBe(0);
    expect(isCash('Cash Settlement')).toBe(true);
  });

  it('leaves cancelled bills out of the "All" total and sums money without float drift', () => {
    const s = summarizeSettlements([
      { status: 'approved', approved_amount: 0.1, paid_amount: 0 },
      { status: 'on_hold', approved_amount: 0.2, paid_amount: 0 },
      { status: 'cancelled', approved_amount: 5000, paid_amount: 0 },
      { status: 'completed', approved_amount: 1000, paid_amount: 900 },
    ]);
    expect(s.all).toEqual({ count: 4, amount: 900.3 });
    expect(s.cancelled).toEqual({ count: 1, amount: 5000 });
    expect(settlementAmount({ status: 'cancelled', approved_amount: 10 })).toBe(0);
    expect(settlementAmount({ status: 'completed', approved_amount: 10, paid_amount: 8 })).toBe(8);
    expect(settlementAmount({ status: 'failed', approved_amount: 10, paid_amount: 0 })).toBe(10);
  });

  it('bill picker: prefers unbilled_amount, falls back to pending_payout labelled "unpaid"', () => {
    expect(billingInfo({ unbilled_amount: 120.5, pending_payout: 900 })).toEqual({ amount: 120.5, label: 'unbilled' });
    expect(billingInfo({ unbilled_amount: 0, pending_payout: 900 })).toEqual({ amount: 0, label: 'unbilled' });
    expect(billingInfo({ pending_payout: 900 })).toEqual({ amount: 900, label: 'unpaid' });
    expect(billingInfo({})).toEqual({ amount: 0, label: 'unpaid' });
  });

  it('bill picker lists active farmers and deactivated ones with something left to bill', () => {
    const farmers = [
      { id: 1, is_active: true, unbilled_amount: 0 },
      { id: 2, is_active: false, unbilled_amount: 0, pending_payout: 500 }, // billed, not unbilled
      { id: 3, is_active: false, unbilled_amount: 75 },
      { id: 4, is_active: false, pending_payout: 0 },
    ];
    expect(billableFarmers(farmers).map((f) => f.id)).toEqual([1, 3]);
  });

  it('formats rupees with two decimals', () => {
    expect(formatINR(1234.5)).toBe('₹1,234.50');
    expect(formatINR(0)).toBe('₹0.00');
    expect(formatINR(undefined)).toBe('₹0.00');
  });
});
