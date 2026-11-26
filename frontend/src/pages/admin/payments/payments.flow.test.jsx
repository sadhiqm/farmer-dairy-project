import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const bill = (over = {}) => ({
  id: 12, farmer_id: 1, farmer_name: 'Basavaraj Patil', farmer_uid: 'DS-FARM-101', period_start: '2026-11-01', period_end: '2026-11-15',
  total_litres: 120.5, calculated_amount: 5200, approved_amount: 5200, paid_amount: 0, payment_mode: 'Direct Deposit',
  reference_no: null, payment_date: null, status: 'approved', status_note: null, created_at: '2026-11-16T05:00:00',
  allowed_transitions: ['completed', 'on_hold', 'failed', 'cancelled'], farmer_bank_last4: '7890', farmer_ifsc: 'SBIN0001234',
  history: [{ id: 1, from_status: null, to_status: 'approved', note: 'Bill generated', admin_name: 'Admin', changed_at: '2026-11-16T05:00:00' }],
  ...over,
});

vi.mock('../../../services/api', () => ({
  api: {
    getFarmers: vi.fn(),
    getSettlements: vi.fn(),
    updateSettlement: vi.fn(),
    createSettlement: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../../services/api';
import { AdminPayments } from '../AdminPayments';

describe('Payments page: status dropdown + confirmation', () => {
  beforeEach(() => {
    api.getFarmers.mockResolvedValue([{ id: 1, full_name: 'Basavaraj Patil', farmer_uid: 'DS-FARM-101', pending_payout: 0 }]);
    api.getSettlements.mockResolvedValue([
      bill(),
      bill({ id: 13, status: 'completed', paid_amount: 900, approved_amount: 900, reference_no: 'UTR1', allowed_transitions: [] }),
      bill({ id: 14, status: 'on_hold', status_note: 'IFSC mismatch', allowed_transitions: ['approved', 'completed', 'cancelled'] }),
    ]);
    api.updateSettlement.mockReset();
  });

  it('shows per-status filters and only the actions each bill allows', async () => {
    render(<AdminPayments />);
    await screen.findByLabelText('Change status of settlement 12');
    expect(screen.getByRole('tab', { name: /Pending payment \(1\)/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /On hold \(1\)/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Paid \(1\)/ })).toBeInTheDocument();
    const held = screen.getByLabelText('Change status of settlement 14');
    expect(within(held).getAllByRole('option').map((o) => o.textContent)).toEqual(['Change status…', 'Resume payment', 'Mark as Paid', 'Cancel bill']);
    expect(screen.queryByLabelText('Change status of settlement 13')).toBeNull(); // paid = final
    expect(screen.getByText('IFSC mismatch')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('tab', { name: /On hold/ }));
    expect(screen.queryByLabelText('Change status of settlement 12')).toBeNull();
  });

  it('mark as paid: blocked until reference + tick, then sends the right request', async () => {
    api.updateSettlement.mockResolvedValue(bill({ status: 'completed', paid_amount: 5200, reference_no: 'SBIN526112345678', allowed_transitions: [] }));
    render(<AdminPayments />);
    fireEvent.change(await screen.findByLabelText('Change status of settlement 12'), { target: { value: 'completed' } });

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/account ending/)).toHaveTextContent('7890');
    const confirm = within(dialog).getByRole('button', { name: /Confirm: Mark as Paid/ });
    expect(confirm).toBeDisabled();

    await userEvent.click(within(dialog).getByRole('checkbox'));
    expect(within(dialog).getByRole('alert')).toHaveTextContent(/reference/); // no UTR yet
    expect(confirm).toBeDisabled();

    await userEvent.type(within(dialog).getByLabelText(/Bank \/ UTR reference/), 'SBIN526112345678');
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);

    await waitFor(() => expect(api.updateSettlement).toHaveBeenCalledTimes(1));
    const [id, payload] = api.updateSettlement.mock.calls[0];
    expect(id).toBe(12);
    expect(payload).toMatchObject({ status: 'completed', reference_no: 'SBIN526112345678', paid_amount: 5200, payment_mode: 'Direct Deposit' });
    expect(await screen.findByRole('status')).toHaveTextContent(/now "Paid".*notified/);
  });

  it('generate bill: lists active farmers plus deactivated ones with unbilled milk, with the right label', async () => {
    api.getFarmers.mockResolvedValue([
      { id: 1, full_name: 'Basavaraj Patil', farmer_uid: 'DS-FARM-101', is_active: true, unbilled_amount: 300, pending_payout: 800 },
      { id: 2, full_name: 'Manjula Gowda', farmer_uid: 'DS-FARM-102', is_active: false, unbilled_amount: 75.5, pending_payout: 75.5 },
      { id: 3, full_name: 'Ravi Kumar', farmer_uid: 'DS-FARM-103', is_active: false, unbilled_amount: 0, pending_payout: 400 },
    ]);
    render(<AdminPayments />);
    await screen.findByLabelText('Change status of settlement 12');
    await userEvent.click(screen.getByRole('button', { name: /Generate Bill/ }));
    const dialog = await screen.findByRole('dialog');
    const options = within(within(dialog).getByLabelText('Farmer *')).getAllByRole('option').map((o) => o.textContent);
    expect(options).toEqual([
      'Basavaraj Patil (DS-FARM-101) — unbilled ₹300.00',
      'Manjula Gowda (DS-FARM-102) [deactivated] — unbilled ₹75.50',
    ]);
  });

  it('generate bill: older API without unbilled_amount labels pending_payout as "unpaid"', async () => {
    render(<AdminPayments />);
    await screen.findByLabelText('Change status of settlement 12');
    await userEvent.click(screen.getByRole('button', { name: /Generate Bill/ }));
    const dialog = await screen.findByRole('dialog');
    expect(within(within(dialog).getByLabelText('Farmer *')).getByRole('option'))
      .toHaveTextContent('Basavaraj Patil (DS-FARM-101) — unpaid ₹0.00');
  });

  it('the "All" total leaves out cancelled bills and counts paid bills at the paid amount', async () => {
    api.getSettlements.mockResolvedValue([
      bill({ approved_amount: 5200 }),
      bill({ id: 13, status: 'completed', paid_amount: 900, approved_amount: 1000, allowed_transitions: [] }),
      bill({ id: 15, status: 'cancelled', approved_amount: 7000, allowed_transitions: [] }),
    ]);
    render(<AdminPayments />);
    expect(await screen.findByRole('tab', { name: /All \(3\)/ })).toHaveTextContent('₹6,100.00');
  });

  it('put on hold: needs a reason (quick-pick works) and shows server errors', async () => {
    api.updateSettlement.mockRejectedValueOnce(new Error('Settlement is already on hold.'));
    render(<AdminPayments />);
    fireEvent.change(await screen.findByLabelText('Change status of settlement 12'), { target: { value: 'on_hold' } });
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('checkbox'));
    const confirm = within(dialog).getByRole('button', { name: /Confirm: Put on hold/ });
    expect(confirm).toBeDisabled();
    await userEvent.click(within(dialog).getByRole('button', { name: /Bank account \/ IFSC details/ }));
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Settlement is already on hold.');
    expect(api.updateSettlement.mock.calls[0][1]).toEqual({ status: 'on_hold', note: 'Bank account / IFSC details missing or incorrect' });
  });
});
