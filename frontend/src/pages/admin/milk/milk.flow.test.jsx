import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { addDaysISO, todayISO } from '../../../lib/dates';

vi.mock('../../../services/api', () => ({
  api: {
    getFarmers: vi.fn(),
    getCollections: vi.fn(),
    getMilkSummary: vi.fn(),
    getCurrentRate: vi.fn(),
    recordCollection: vi.fn(),
    correctCollection: vi.fn(),
    voidMilkRecord: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../../services/api';
import { AdminMilkCollection } from '../AdminMilkCollection';

const farmer = (id, full_name, uid, is_active = true) => ({
  id, full_name, farmer_uid: uid, phone: `90000000${id}`, village: 'Hosahalli', is_active, pending_payout: 0,
});
const FARMERS = [
  farmer(1, 'Anand Rao', 'DS-FARM-101'),
  farmer(2, 'Basavaraj Patil', 'DS-FARM-102'),
  farmer(3, 'Chandra Gowda', 'DS-FARM-103', false), // deactivated
];
const formulaRule = {
  id: 1, rule_name: 'Standard', version: '1.0', calculation_method: 'fat_snf_formula', flat_rate: 40, base_rate: 41,
  base_fat: 4, base_snf: 8.5, fat_rate_step: 0.45, snf_rate_step: 0.3, min_rate: 20, max_rate: 80,
};
const oldFlatRule = { ...formulaRule, id: 2, rule_name: 'Old flat', calculation_method: 'flat_rate', flat_rate: 38.5 };

const row = (id, over = {}) => ({
  id, farmer_id: 1, farmer_name: 'Anand Rao', farmer_uid: 'DS-FARM-101', collection_date: '2026-11-20', session: 'morning',
  quantity_litres: 10, fat_percentage: 4, snf_percentage: 8.5, rate_per_litre: 41, total_amount: 410,
  payment_status: 'pending', record_status: 'recorded', audits: [], ...over,
});
const saved = (over = {}) => ({ ...row(99), farmer_id: 2, farmer_name: 'Basavaraj Patil', farmer_uid: 'DS-FARM-102', ...over });
const conflict = (message) => Object.assign(new Error(message), { status: 409 });

const farmerSelect = () => screen.getByRole('combobox', { name: /Search & Select Registered Farmer/ });
const saveButton = () => screen.getByRole('button', { name: /Save Record/ });

async function renderPage() {
  render(<AdminMilkCollection />);
  await waitFor(() => expect(farmerSelect()).toHaveValue('1'));
  await waitFor(() => expect(screen.getByTestId('preview-rate')).toHaveTextContent('₹41.00'));
}

beforeEach(() => {
  api.getFarmers.mockResolvedValue(FARMERS);
  api.getCollections.mockResolvedValue([row(1)]);
  api.getMilkSummary.mockResolvedValue({ total_litres: 10, total_amount: 410, total_records: 1, morning_litres: 10, evening_litres: 0 });
  api.getCurrentRate.mockImplementation(async (date) => (date === todayISO() ? formulaRule : oldFlatRule));
  api.recordCollection.mockReset();
  api.correctCollection.mockReset();
  api.voidMilkRecord.mockReset();
});

describe('milk entry: farmer picker', () => {
  it('saves under the farmer the search narrowed to, not the previously selected one (regression)', async () => {
    api.recordCollection.mockResolvedValue(saved());
    await renderPage();

    // Deactivated farmers are not offered at all.
    const options = within(farmerSelect()).getAllByRole('option').map((o) => o.textContent);
    expect(options.some((t) => t.includes('Chandra'))).toBe(false);
    expect(screen.getByText(/1 deactivated farmer is not listed/)).toBeInTheDocument();

    // Anand (#1) is preselected; typing a search shows only Basavaraj (#2) in the list.
    await userEvent.type(screen.getByPlaceholderText(/Type name, UID/), 'Basav');
    expect(farmerSelect()).toHaveValue('2');
    expect(screen.getByText('Active Member')).toBeInTheDocument();
    expect(screen.getByText('Basavaraj Patil', { selector: 'strong' })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '10.25');
    await userEvent.click(saveButton());

    await waitFor(() => expect(api.recordCollection).toHaveBeenCalledTimes(1));
    const [payload, allowDuplicate, overwrite] = api.recordCollection.mock.calls[0];
    expect(payload).toMatchObject({ farmer_id: 2, quantity_litres: 10.25, collection_date: todayISO(), session: 'morning' });
    expect(allowDuplicate).toBe(false);
    expect(overwrite).toBe(false);

    // Clearing the search keeps the farmer that was on screen.
    await userEvent.clear(screen.getByPlaceholderText(/Type name, UID/));
    expect(farmerSelect()).toHaveValue('2');
  });

  it('disables Save when the search matches no active farmer', async () => {
    await renderPage();
    await userEvent.type(screen.getByPlaceholderText(/Type name, UID/), 'Chandra');
    expect(farmerSelect()).toHaveValue('');
    expect(screen.getByRole('option', { name: 'No matching active farmers found' })).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });
});

describe('milk entry: date, rate preview and validation', () => {
  it('uses the rate rule of the selected collection date and limits the date input', async () => {
    await renderPage();
    const date = screen.getByLabelText('Collection Date *');
    expect(date).toHaveAttribute('max', todayISO());
    expect(date).toHaveAttribute('min', addDaysISO(todayISO(), -365));
    expect(screen.getByLabelText('Quantity (L) *')).toHaveAttribute('step', '0.01');
    expect(screen.getByLabelText('Fat % *')).toHaveAttribute('min', '1');
    expect(screen.getByLabelText('Fat % *')).toHaveAttribute('max', '15');
    expect(screen.getByLabelText('SNF % *')).toHaveAttribute('min', '4');
    expect(api.getCurrentRate).toHaveBeenCalledWith(todayISO());

    const older = addDaysISO(todayISO(), -2);
    fireEvent.change(date, { target: { value: older } });
    await waitFor(() => expect(api.getCurrentRate).toHaveBeenLastCalledWith(older));
    await waitFor(() => expect(screen.getByTestId('preview-rate')).toHaveTextContent('₹38.50'));
    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '2');
    expect(screen.getByTestId('preview-amount')).toHaveTextContent('₹77.00');
  });

  it('asks before saving an entry more than 3 days back', async () => {
    api.recordCollection.mockResolvedValue(saved());
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    await renderPage();
    const old = addDaysISO(todayISO(), -5);
    fireEvent.change(screen.getByLabelText('Collection Date *'), { target: { value: old } });
    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '8');

    await userEvent.click(saveButton());
    expect(confirm).toHaveBeenCalledWith(`Saving milk for ${old}, 5 days ago — continue?`);
    expect(api.recordCollection).not.toHaveBeenCalled();

    await userEvent.click(saveButton());
    await waitFor(() => expect(api.recordCollection).toHaveBeenCalledTimes(1));
    expect(api.recordCollection.mock.calls[0][0].collection_date).toBe(old);
  });

  it('shows server validation messages verbatim', async () => {
    api.recordCollection.mockRejectedValue(Object.assign(new Error('fat_percentage: Input should be less than or equal to 15'), { status: 422 }));
    await renderPage();
    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '5');
    await userEvent.click(saveButton());
    expect(await screen.findByTestId('milk-form-error')).toHaveTextContent('fat_percentage: Input should be less than or equal to 15');
  });
});

describe('milk entry: duplicate / overwrite', () => {
  it('shows overwrite errors inside the dialog and blocks a double submit', async () => {
    let rejectOverwrite;
    api.recordCollection
      .mockRejectedValueOnce(conflict('Duplicate entry: A record already exists for Anand Rao on 2026-11-21 (Morning session).'))
      .mockImplementationOnce(() => new Promise((_, reject) => { rejectOverwrite = reject; }));
    await renderPage();
    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '12');
    await userEvent.click(saveButton());

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('Duplicate Record Detected');
    const confirm = within(dialog).getByRole('button', { name: 'Confirm Overwrite' });
    await userEvent.click(confirm);
    expect(api.recordCollection).toHaveBeenCalledTimes(2);
    expect(api.recordCollection.mock.calls[1]).toEqual([api.recordCollection.mock.calls[0][0], true, true]);

    const busy = within(dialog).getByRole('button', { name: 'Overwriting…' });
    expect(busy).toBeDisabled();
    fireEvent.click(busy);
    expect(api.recordCollection).toHaveBeenCalledTimes(2); // no second overwrite request

    rejectOverwrite(conflict('This record is part of an approved/settled payment and cannot be overwritten.'));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('cannot be overwritten');
    expect(screen.queryByTestId('milk-form-error')).toBeNull();
  });

  it('does not offer an overwrite when the slot holds a billed record', async () => {
    api.recordCollection.mockRejectedValue(conflict('A billed record already exists for this farmer, date and session.'));
    await renderPage();
    await userEvent.type(screen.getByLabelText('Quantity (L) *'), '12');
    await userEvent.click(saveButton());
    expect(await screen.findByTestId('milk-form-error')).toHaveTextContent('A billed record already exists');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('milk history: server-side filters and paging', () => {
  it('sends filters to the server, shows its totals and loads more pages', async () => {
    const firstPage = Array.from({ length: 51 }, (_, i) => row(200 - i));
    api.getCollections.mockImplementation(async (p) => (p.offset === 0 ? firstPage : [row(10), row(9)]));
    api.getMilkSummary.mockResolvedValue({ total_litres: 520, total_amount: 21320.5, total_records: 52, morning_litres: 300, evening_litres: 220 });
    await renderPage();

    await waitFor(() => expect(screen.getByTestId('history-count')).toHaveTextContent('Showing 50 of 52 records'));
    expect(api.getCollections).toHaveBeenCalledWith({ limit: 51, offset: 0 });
    expect(screen.getByTestId('history-summary')).toHaveTextContent('₹21,320.50');

    await userEvent.click(screen.getByRole('button', { name: 'Load more records' }));
    await waitFor(() => expect(screen.getByTestId('history-count')).toHaveTextContent('Showing 52 of 52 records'));
    expect(api.getCollections).toHaveBeenLastCalledWith({ limit: 51, offset: 50 });
    expect(screen.queryByRole('button', { name: 'Load more records' })).toBeNull();

    fireEvent.change(screen.getByLabelText('History payment status'), { target: { value: 'settled' } });
    fireEvent.change(screen.getByLabelText('History session'), { target: { value: 'evening' } });
    await userEvent.type(screen.getByLabelText('Search history by farmer'), 'Anand');
    const expected = { search: 'Anand', session: 'evening', payment_status: 'settled' };
    await waitFor(() => expect(api.getMilkSummary).toHaveBeenLastCalledWith(expected));
    expect(api.getCollections).toHaveBeenLastCalledWith({ ...expected, limit: 51, offset: 0 });
  });

  it('labels removed (void) rows and offers no correction for them', async () => {
    api.getCollections.mockResolvedValue([row(5, { payment_status: 'void', record_status: 'void' })]);
    await renderPage();
    expect(await screen.findByText('Removed')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Correct' })).toBeNull();
  });
});

describe('correction modal: remove a wrong entry', () => {
  it('needs a reason, shows 409 messages and reloads after removal', async () => {
    api.voidMilkRecord
      .mockRejectedValueOnce(conflict('This record is already billed and cannot be removed.'))
      .mockResolvedValueOnce({ message: 'Milk record #1 removed.' });
    await renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Correct' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText(/Audit Correction Reason/)).toHaveAttribute('maxLength', '255');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove this entry' }));
    const confirm = within(dialog).getByRole('button', { name: 'Confirm removal' });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText('Reason for removal *'), 'Entered for the wrong farmer');
    expect(within(dialog).getByLabelText('Reason for removal *')).toHaveAttribute('maxLength', '255');
    await userEvent.click(confirm);
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('already billed and cannot be removed');
    expect(api.voidMilkRecord).toHaveBeenCalledWith(1, 'Entered for the wrong farmer');

    const loadsBefore = api.getCollections.mock.calls.length;
    await userEvent.click(confirm);
    expect(await screen.findByRole('status')).toHaveTextContent('Milk record #1 removed.');
    expect(screen.queryByRole('dialog')).toBeNull();
    await waitFor(() => expect(api.getCollections.mock.calls.length).toBeGreaterThan(loadsBefore));
  });

  it('is not offered for billed records', async () => {
    api.getCollections.mockResolvedValue([row(7, { payment_status: 'approved' })]);
    await renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Correct' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByRole('button', { name: 'Remove this entry' })).toBeNull();
    expect(dialog).toHaveTextContent('already on a bill');
  });
});
