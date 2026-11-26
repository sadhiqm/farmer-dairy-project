import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../../../services/api', () => ({
  api: {
    getFarmerClearance: vi.fn(),
    updateFarmer: vi.fn(),
    resetFarmerPin: vi.fn(),
    deleteFarmer: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../../services/api';
import { FarmerAccountPanel } from './FarmerAccountPanel';

const farmer = { id: 7, farmer_uid: 'DS-FARM-107', full_name: 'Ravi Kumar', phone: '9845012345', village: 'Hosahalli', is_active: true, sms_enabled: true };
const clearance = (over = {}) => ({
  can_deactivate: true, blockers: [], can_delete: false, milk_records_total: 12, bills_total: 2, ...over,
});

function renderPanel(props = {}) {
  const onChanged = vi.fn();
  render(<MemoryRouter><FarmerAccountPanel farmer={farmer} canDelete onChanged={onChanged} {...props} /></MemoryRouter>);
  return onChanged;
}

describe('Farmer account panel', () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
  });

  it('blocks deactivation and lists what must be cleared first', async () => {
    api.getFarmerClearance.mockResolvedValue(clearance({
      can_deactivate: false,
      blockers: ['3 milk record(s) worth Rs 1200.00 are not billed yet', 'Bill #12 is on hold - mark it paid or cancel it.'],
    }));
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Deactivate/ }));
    expect(await screen.findByText(/not billed yet/)).toBeInTheDocument();
    expect(screen.getByText(/Bill #12 is on hold/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Payments & Settlements/ })).toHaveAttribute('href', '/admin/payments');
    expect(screen.queryByRole('button', { name: 'Deactivate farmer' })).not.toBeInTheDocument();
    expect(api.updateFarmer).not.toHaveBeenCalled();
  });

  it('deactivates once everything is cleared', async () => {
    api.getFarmerClearance.mockResolvedValue(clearance());
    api.updateFarmer.mockResolvedValue({ ...farmer, is_active: false });
    const onChanged = renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Deactivate/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Deactivate farmer' }));
    await waitFor(() => expect(api.updateFarmer).toHaveBeenCalledWith(7, { is_active: false }));
    expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ is_active: false }));
  });

  it('refuses delete for farmers with a ledger and needs the UID typed otherwise', async () => {
    api.getFarmerClearance.mockResolvedValueOnce(clearance());
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Delete/ }));
    expect(await screen.findByText(/must stay in the ledger/)).toBeInTheDocument();

    api.getFarmerClearance.mockResolvedValueOnce(clearance({ can_delete: true, milk_records_total: 0, bills_total: 0 }));
    api.deleteFarmer.mockResolvedValue({ message: 'Deleted Ravi Kumar (DS-FARM-107).' });
    await userEvent.click(screen.getByRole('button', { name: /Delete…/ }));
    const confirm = await screen.findByRole('button', { name: 'Delete permanently' });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByPlaceholderText('DS-FARM-107'), 'ds-farm-107');
    expect(confirm).toBeEnabled();
  });

  it('does not offer delete to supervisors and validates a new PIN', async () => {
    renderPanel({ canDelete: false });
    expect(screen.queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Reset PIN' }));
    const input = screen.getByDisplayValue(/^\d{4}$/);
    await userEvent.clear(input);
    await userEvent.type(input, '1111');
    await userEvent.click(screen.getByRole('button', { name: 'Set new PIN' }));
    expect(await screen.findByText(/less guessable/)).toBeInTheDocument();
    expect(api.resetFarmerPin).not.toHaveBeenCalled();
  });

  it('checks the edit form before saving', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: 'Edit details' }));
    const phone = screen.getByDisplayValue('9845012345');
    await userEvent.clear(phone);
    await userEvent.type(phone, '12345');
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText(/valid 10-digit mobile/)).toBeInTheDocument();
    expect(api.updateFarmer).not.toHaveBeenCalled();
  });
});
