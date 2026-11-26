import { describe, it, expect } from 'vitest';
import {
  backdateConfirmMessage, collectionDateError, entryDateBounds, filterFarmers, historyFilterParams,
  isActiveFarmer, isDuplicateConflict, paymentStatusLabel, readingsError, reasonError, resolveSelection,
} from './milkUtils';

const farmers = [
  { id: 1, full_name: 'Anand Rao', farmer_uid: 'DS-FARM-101', phone: '9000000001', village: 'Hosahalli', is_active: true },
  { id: 2, full_name: 'Basavaraj Patil', farmer_uid: 'DS-FARM-102', phone: '9000000002', village: 'Bhadravati', is_active: true },
  { id: 3, full_name: 'Chandra', farmer_uid: 'DS-FARM-103', phone: null, village: null, is_active: false },
];

describe('farmer picker helpers', () => {
  it('offers only active farmers', () => {
    expect(farmers.filter(isActiveFarmer).map((f) => f.id)).toEqual([1, 2]);
    expect(isActiveFarmer({ is_active: undefined })).toBe(false);
  });

  it('filters by name, UID, phone and village (null-safe)', () => {
    expect(filterFarmers(farmers, 'basav').map((f) => f.id)).toEqual([2]);
    expect(filterFarmers(farmers, 'farm-101').map((f) => f.id)).toEqual([1]);
    expect(filterFarmers(farmers, '0000002').map((f) => f.id)).toEqual([2]);
    expect(filterFarmers(farmers, 'bhadra').map((f) => f.id)).toEqual([2]);
    expect(filterFarmers(farmers, '  ')).toBe(farmers);
  });

  it('keeps the selection while it is visible, else falls back to what the <select> shows', () => {
    expect(resolveSelection(farmers, '2')).toBe('2');
    expect(resolveSelection(farmers, 2)).toBe('2');
    expect(resolveSelection([farmers[1]], '1')).toBe('2'); // search hid #1 -> #2 is on screen
    expect(resolveSelection(farmers, '')).toBe('1');
    expect(resolveSelection([], '1')).toBe('');
  });
});

describe('collection date rules', () => {
  const today = '2026-11-21';
  it('allows today back to 365 days ago', () => {
    expect(entryDateBounds(today)).toEqual({ min: '2025-11-21', max: '2026-11-21' });
    expect(collectionDateError(today, today)).toBe('');
    expect(collectionDateError('2025-11-21', today)).toBe('');
    expect(collectionDateError('2025-11-20', today)).toMatch(/365 days/);
    expect(collectionDateError('2026-11-22', today)).toMatch(/future/);
    expect(collectionDateError('', today)).toMatch(/valid/);
  });

  it('asks for confirmation only beyond 3 days back', () => {
    expect(backdateConfirmMessage('2026-11-18', today)).toBeNull();
    expect(backdateConfirmMessage('2026-11-17', today)).toBe('Saving milk for 2026-11-17, 4 days ago — continue?');
    expect(backdateConfirmMessage('nope', today)).toBeNull();
  });
});

describe('readings and reasons (server bounds)', () => {
  it('checks quantity 0.1–1000 L with at most two decimals', () => {
    expect(readingsError({ quantity: '12.25' })).toBe('');
    expect(readingsError({ quantity: '' })).toMatch(/quantity/);
    expect(readingsError({ quantity: '0.05' })).toMatch(/at least 0.1/);
    expect(readingsError({ quantity: '1000.01' })).toMatch(/1000/);
    expect(readingsError({ quantity: '1.234' })).toMatch(/2 decimals/);
  });

  it('checks fat 1–15 and SNF 4–15, required only for formula rules', () => {
    expect(readingsError({ quantity: '5', fat: '', snf: '' })).toBe('');
    expect(readingsError({ quantity: '5', fat: '', snf: '8.5', requireFatSnf: true })).toMatch(/fat/i);
    expect(readingsError({ quantity: '5', fat: '0.5', snf: '8.5' })).toMatch(/Fat % must be between 1.0 and 15.0/);
    expect(readingsError({ quantity: '5', fat: '4', snf: '3.9' })).toMatch(/SNF % must be between 4.0 and 15.0/);
    expect(readingsError({ quantity: '5', fat: '15', snf: '15' })).toBe('');
  });

  it('requires a 3–255 character reason', () => {
    expect(reasonError('ok')).toMatch(/at least 3/);
    expect(reasonError('  Wrong farmer  ')).toBe('');
    expect(reasonError('x'.repeat(256))).toMatch(/255/);
  });
});

describe('server responses', () => {
  it('only a plain "Duplicate entry" 409 can be overwritten', () => {
    const err = (status, message) => Object.assign(new Error(message), { status });
    expect(isDuplicateConflict(err(409, 'Duplicate entry: A record already exists'))).toBe(true);
    expect(isDuplicateConflict(err(409, 'A billed record already exists for this slot.'))).toBe(false);
    expect(isDuplicateConflict(err(422, 'Duplicate entry'))).toBe(false);
    expect(isDuplicateConflict(null)).toBe(false);
  });

  it('builds identical list/summary filters, dropping "all" and blanks', () => {
    expect(historyFilterParams({})).toEqual({
      search: undefined, start_date: undefined, end_date: undefined, session: undefined, payment_status: undefined,
    });
    expect(historyFilterParams({ search: ' Anand ', startDate: '2026-11-01', endDate: '2026-11-21', session: 'morning', paymentStatus: 'pending' }))
      .toEqual({ search: 'Anand', start_date: '2026-11-01', end_date: '2026-11-21', session: 'morning', payment_status: 'pending' });
  });

  it('labels voided records as Removed', () => {
    expect(paymentStatusLabel({ payment_status: 'void', record_status: 'void' })).toBe('Removed');
    expect(paymentStatusLabel({ payment_status: 'pending', record_status: 'void' })).toBe('Removed');
    expect(paymentStatusLabel({ payment_status: 'settled' })).toBe('settled');
  });
});
