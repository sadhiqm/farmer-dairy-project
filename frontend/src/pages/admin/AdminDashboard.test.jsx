import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../../services/api', () => ({
  api: {
    getDashboardSummary: vi.fn(),
    getTrends: vi.fn(),
    getQuality: vi.fn(),
    getCollections: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../services/api';
import { AdminDashboard } from './AdminDashboard';

const summary = {
  total_farmers: 5,
  today_collection: { total_litres: 10, morning_litres: 6, evening_litres: 4 },
  monthly_collection: { total_litres: 100, total_amount: 4300.5 },
  financials: { pending_amount: 430, completed_settlements: 1200.25 },
  upcoming_vaccinations: 1,
};

describe('AdminDashboard', () => {
  beforeEach(() => {
    api.getDashboardSummary.mockResolvedValue(summary);
    api.getTrends.mockResolvedValue([]);
    api.getQuality.mockResolvedValue({ fat_distribution: [] });
    api.getCollections.mockResolvedValue([]);
  });

  const mount = () => render(<MemoryRouter><AdminDashboard /></MemoryRouter>);

  it('shows money with two decimals', async () => {
    mount();
    expect(await screen.findByText('Value: ₹4,300.50')).toBeInTheDocument();
    expect(screen.getByText('₹430.00')).toBeInTheDocument();
    expect(screen.getByText('Settled: ₹1,200.25')).toBeInTheDocument();
  });

  it('shows an error with Retry instead of zeros when a request fails', async () => {
    api.getQuality.mockRejectedValueOnce(new Error('Request failed (500)'));
    mount();
    expect(await screen.findByRole('alert')).toHaveTextContent('Request failed (500)');
    expect(screen.queryByText('REGISTERED FARMERS')).toBeNull();

    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('REGISTERED FARMERS')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(api.getDashboardSummary).toHaveBeenCalledTimes(2);
  });
});
