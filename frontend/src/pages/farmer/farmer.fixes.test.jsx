import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { passbookPeriod } from './passbook/passbookUtils';
import { deductionAmount } from '../../lib/paymentStatus';
import { ruleRatePerLitre } from './farmerRate';

vi.mock('../../services/api', () => ({
  api: {
    getTodaySummary: vi.fn(),
    getPassbook: vi.fn(),
    getCurrentRate: vi.fn(),
    getReminders: vi.fn(),
    getSettlements: vi.fn(),
    downloadPassbookPdf: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({
    user: { role: 'farmer', id: 1, name: 'Basavaraj', farmer_uid: 'DS-FARM-101', cooperative: { id: 1, name: 'Coop' } },
    language: 'en',
  }),
}));

import { api } from '../../services/api';
import { FarmerHome } from './FarmerHome';
import { FarmerPassbook } from './FarmerPassbook';

const passbook = (over = {}) => ({
  farmer_id: 1, farmer_name: 'Basavaraj', farmer_uid: 'DS-FARM-101', cooperative_name: 'Coop', cooperative_code: 'C',
  total_litres: 10, avg_fat: 4, avg_snf: 8.5, total_earnings: 1234.5, paid_amount: 1000, pending_amount: 234.5,
  records: [], ...over,
});
const formula = { calculation_method: 'fat_snf_formula', base_rate: 41, flat_rate: 38.5 };

describe('passbook helpers', () => {
  it('builds statement periods from LOCAL dates', () => {
    const now = new Date(2026, 11, 1, 0, 30); // 00:30 on 1 Dec (still 30 Nov in UTC from IST)
    expect(passbookPeriod('this_month', '', '', now)).toEqual({ start: '2026-12-01', end: '2026-12-01' });
    expect(passbookPeriod('prev_month', '', '', now)).toEqual({ start: '2026-11-01', end: '2026-11-30' });
    expect(passbookPeriod('week', '', '', now)).toEqual({ start: '2026-11-25', end: '2026-12-01' });
    expect(passbookPeriod('custom', '2026-10-01', '2026-10-15', now)).toEqual({ start: '2026-10-01', end: '2026-10-15' });
    expect(passbookPeriod('custom', '', '', now)).toEqual({ start: '2026-12-01', end: '2026-12-01' });
  });

  it('recognises a numeric deductions field only', () => {
    expect(deductionAmount({ total_deductions: 50 })).toBe(50);
    expect(deductionAmount({ deductions: 0 })).toBe(0);
    expect(deductionAmount({ deductions: 'n/a' })).toBeNull();
    expect(deductionAmount({})).toBeNull();
    expect(deductionAmount(null)).toBeNull();
  });

  it('rate today: flat_rate for flat rules, base_rate otherwise', () => {
    expect(ruleRatePerLitre(formula)).toBe(41);
    expect(ruleRatePerLitre({ ...formula, calculation_method: 'flat_rate' })).toBe(38.5);
    expect(ruleRatePerLitre({ ...formula, calculation_method: 'flat_rate', flat_rate: null })).toBe(41);
    expect(ruleRatePerLitre({ ...formula, calculation_method: 'flat_rate', flat_rate: 0 })).toBe(0);
    expect(ruleRatePerLitre(null)).toBeNull();
  });
});

describe('FarmerHome', () => {
  beforeEach(() => {
    api.getTodaySummary.mockResolvedValue({ morning_litres: 5, evening_litres: 3, total_amount: 320, total_entries: 2 });
    api.getPassbook.mockResolvedValue(passbook());
    api.getReminders.mockResolvedValue([]);
  });
  afterEach(() => { delete window.speechSynthesis; delete window.SpeechSynthesisUtterance; });

  it('shows (and speaks) the flat rate for a flat-rate rule, with 2-decimal money', async () => {
    api.getCurrentRate.mockResolvedValue({ ...formula, calculation_method: 'flat_rate' });
    const spoken = [];
    window.speechSynthesis = { cancel: vi.fn(), speak: vi.fn((u) => spoken.push(u.text)) };
    window.SpeechSynthesisUtterance = function Utterance(text) { this.text = text; };
    render(<MemoryRouter><FarmerHome /></MemoryRouter>);

    expect(await screen.findByText('₹38.50/L')).toBeInTheDocument();
    expect(screen.getByText('₹1,234.50')).toBeInTheDocument();
    expect(screen.getByText('Paid: ₹1,000.00')).toBeInTheDocument();

    screen.getByLabelText('Listen to summary spoken aloud').click();
    expect(spoken[0]).toContain('Current milk rate is ₹38.50 per litre');
  });

  it('shows the base rate for a fat/SNF rule', async () => {
    api.getCurrentRate.mockResolvedValue(formula);
    render(<MemoryRouter><FarmerHome /></MemoryRouter>);
    expect(await screen.findByText('₹41.00/L')).toBeInTheDocument();
  });
});

describe('FarmerPassbook', () => {
  beforeEach(() => {
    api.getSettlements.mockResolvedValue([]);
  });

  it('formats amounts with 2 decimals and hides deductions when the server sends none', async () => {
    api.getPassbook.mockResolvedValue(passbook());
    render(<MemoryRouter><FarmerPassbook /></MemoryRouter>);
    expect(await screen.findByText('₹1,234.50')).toBeInTheDocument();
    expect(screen.getByText('₹1,000.00')).toBeInTheDocument();
    expect(screen.getByText('₹234.50')).toBeInTheDocument();
    expect(screen.queryByText('Deductions')).toBeNull();
  });

  it('shows deductions when the server reports them', async () => {
    api.getPassbook.mockResolvedValue(passbook({ total_deductions: 75 }));
    render(<MemoryRouter><FarmerPassbook /></MemoryRouter>);
    expect(await screen.findByText('Deductions')).toBeInTheDocument();
    expect(screen.getByText('₹75.00')).toBeInTheDocument();
  });

  it('requests the current month in local dates', async () => {
    api.getPassbook.mockResolvedValue(passbook());
    render(<MemoryRouter><FarmerPassbook /></MemoryRouter>);
    await waitFor(() => expect(api.getPassbook).toHaveBeenCalled());
    const { start, end } = passbookPeriod('this_month');
    expect(api.getPassbook.mock.calls[0][0]).toEqual({ start_date: start, end_date: end });
  });
});
