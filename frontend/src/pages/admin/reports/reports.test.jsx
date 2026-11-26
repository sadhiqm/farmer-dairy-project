import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { presetRange, rangeError, sumMoney, toISODate } from './reportUtils';

vi.mock('../../../services/api', () => ({
  api: {
    getFarmerReport: vi.fn(),
    getCollectionReport: vi.fn(),
    downloadFarmerReportCsv: vi.fn(),
    downloadDailyReportCsv: vi.fn(),
    downloadCollectionsCsv: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../../services/api';
import { AdminReports } from '../AdminReports';

const farmerReport = {
  start_date: '2026-11-01', end_date: '2026-11-21',
  totals: { farmers: 2, sessions: 3, total_litres: 30.3, milk_value: 1300.3, paid_amount: 0.1, approved_amount: 0.2, pending_amount: 1300, avg_fat: 4.15, avg_snf: 8.55 },
  rows: [
    { farmer_id: 1, farmer_uid: 'DS-FARM-101', full_name: 'Basavaraj Patil', village: 'Hosahalli', is_active: true, sessions: 2, total_litres: 20, avg_fat: 4.2, avg_snf: 8.6, milk_value: 860.1, paid_amount: 0.1, approved_amount: 0, pending_amount: 860, last_collection_date: '2026-11-20' },
    { farmer_id: 2, farmer_uid: 'DS-FARM-102', full_name: 'Manjula Gowda', village: 'Bhadravati', is_active: false, sessions: 1, total_litres: 10.3, avg_fat: 4.1, avg_snf: 8.5, milk_value: 440.2, paid_amount: 0, approved_amount: 0.2, pending_amount: 440, last_collection_date: '2026-11-19' },
  ],
};
const collectionReport = {
  start_date: '2026-11-01', end_date: '2026-11-21',
  totals: { days_with_collection: 1, entries: 3, farmers: 2, total_litres: 30.3, morning_litres: 20, evening_litres: 10.3, milk_value: 1300.3, avg_fat: 4.15, avg_snf: 8.55, avg_daily_litres: 30.3 },
  days: [{ date: '2026-11-19', entries: 3, farmers: 2, morning_litres: 20, evening_litres: 10.3, total_litres: 30.3, avg_fat: 4.15, avg_snf: 8.55, milk_value: 1300.3 }],
};

describe('report helpers', () => {
  it('builds preset ranges from local dates', () => {
    const today = new Date(2026, 0, 15);
    expect(presetRange('this_month', today)).toEqual({ start: '2026-01-01', end: '2026-01-15' });
    expect(presetRange('last_month', today)).toEqual({ start: '2025-12-01', end: '2025-12-31' });
    expect(presetRange('last_7', today)).toEqual({ start: '2026-01-09', end: '2026-01-15' });
    expect(toISODate(new Date(2026, 1, 3))).toBe('2026-02-03');
  });

  it('validates ranges like the API does', () => {
    expect(rangeError('2026-01-01', '2026-01-31')).toBe('');
    expect(rangeError('2026-02-01', '2026-01-01')).toMatch(/after/);
    expect(rangeError('2024-01-01', '2024-12-31')).toBe(''); // 366 days
    expect(rangeError('2024-01-01', '2025-01-01')).toMatch(/366/);
    expect(rangeError('', '2026-01-01')).toMatch(/both/);
  });

  it('sums money in paise', () => {
    expect(sumMoney([{ a: 0.1 }, { a: 0.2 }], 'a')).toBe(0.3);
  });
});

describe('AdminReports page', () => {
  beforeEach(() => {
    api.getFarmerReport.mockResolvedValue(farmerReport);
    api.getCollectionReport.mockResolvedValue(collectionReport);
    api.downloadFarmerReportCsv.mockResolvedValue(undefined);
    api.downloadDailyReportCsv.mockResolvedValue(undefined);
    api.downloadCollectionsCsv.mockResolvedValue(undefined);
  });

  it('loads this month, shows cards, searchable farmer table and day-wise tab', async () => {
    render(<AdminReports />);
    expect(await screen.findByText('Basavaraj Patil')).toBeTruthy();
    const { start, end } = presetRange('this_month');
    expect(api.getFarmerReport).toHaveBeenCalledWith({ start_date: start, end_date: end });
    expect(api.getCollectionReport).toHaveBeenCalledWith({ start_date: start, end_date: end });
    expect(screen.getAllByText('₹1,300.30').length).toBeGreaterThan(0); // card + totals row
    expect(screen.getByText('Inactive')).toBeTruthy();

    fireEvent.change(screen.getByLabelText('Search farmers'), { target: { value: 'bhadra' } });
    expect(screen.queryByText('Basavaraj Patil')).toBeNull();
    expect(screen.getByText('Showing 1 of 2 farmers')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Search farmers'), { target: { value: 'nobody' } });
    expect(screen.getByText('No farmers match "nobody"')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Day-wise collections' }));
    const table = screen.getByRole('table');
    expect(within(table).getByText('Total · 1 days')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Day-wise CSV/ }));
    await waitFor(() => expect(api.downloadDailyReportCsv).toHaveBeenCalledWith(start, end));
  });

  it('shows a Deductions column only when the rows carry a numeric deductions field', async () => {
    const { unmount } = render(<AdminReports />);
    await screen.findByText('Basavaraj Patil');
    expect(screen.queryByRole('columnheader', { name: 'Deductions' })).toBeNull();
    unmount();

    api.getFarmerReport.mockResolvedValue({
      ...farmerReport,
      rows: [{ ...farmerReport.rows[0], total_deductions: 25.5 }, { ...farmerReport.rows[1], total_deductions: 10 }],
    });
    render(<AdminReports />);
    await screen.findByText('Basavaraj Patil');
    expect(screen.getByRole('columnheader', { name: 'Deductions' })).toBeTruthy();
    expect(screen.getByText('₹25.50')).toBeTruthy();
    expect(screen.getByText('₹35.50')).toBeTruthy(); // totals row (summed in paise)
  });

  it('reloads for a preset and disables CSV buttons while downloading', async () => {
    let finish;
    api.downloadFarmerReportCsv.mockImplementation(() => new Promise((r) => { finish = r; }));
    render(<AdminReports />);
    await screen.findByText('Basavaraj Patil');

    fireEvent.click(screen.getByRole('button', { name: 'Last month' }));
    const lm = presetRange('last_month');
    await waitFor(() => expect(api.getFarmerReport).toHaveBeenLastCalledWith({ start_date: lm.start, end_date: lm.end }));

    fireEvent.click(screen.getByRole('button', { name: /Farmer report CSV/ }));
    expect(await screen.findByText('Preparing CSV…')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Raw collections CSV/ }).disabled).toBe(true);
    finish();
    await waitFor(() => expect(screen.getByRole('button', { name: /Raw collections CSV/ }).disabled).toBe(false));
    expect(api.downloadFarmerReportCsv).toHaveBeenCalledWith(lm.start, lm.end);
  });

  it('shows the empty state, custom-range validation and load errors', async () => {
    api.getFarmerReport.mockResolvedValue({ ...farmerReport, rows: [], totals: { farmers: 0 } });
    api.getCollectionReport.mockResolvedValue({ ...collectionReport, days: [], totals: { days_with_collection: 0 } });
    render(<AdminReports />);
    expect(await screen.findByText('No collections in this period')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Custom' }));
    fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2026-02-01' } });
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2026-01-01' } });
    expect(screen.getByRole('alert').textContent).toMatch(/after end date/);

    api.getFarmerReport.mockRejectedValueOnce(new Error('Server unavailable'));
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2026-02-10' } });
    expect((await screen.findByRole('alert')).textContent).toMatch(/Server unavailable/);
    fireEvent.click(screen.getByRole('button', { name: /Retry/ }));
    expect(await screen.findByText('No collections in this period')).toBeTruthy();
  });
});
