// Admin cattle care: a failed herd load is shown as an error (not an empty herd), forms cannot be
// submitted twice, and emptied number fields are sent as "no value".
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../../../services/api', () => ({
  api: {
    getFarmers: vi.fn(),
    getCattle: vi.fn(),
    getReminders: vi.fn(),
    getReminderTemplates: vi.fn(),
    createCattle: vi.fn(),
    createReminder: vi.fn(),
    updateCattle: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

import { api } from '../../../services/api';
import { AdminCattleCare } from '../AdminCattleCare';
import { numberOrNull } from './useCattleCare';

const farmer = { id: 1, farmer_uid: 'DS-FARM-101', full_name: 'Basavaraj Patil' };
const cow = { id: 5, farmer_id: 1, farmer_name: 'Basavaraj Patil', tag_number: 'KA-1', name: 'Ganga', breed: 'Gir',
  milking_status: 'Milking', age_years: 4, daily_yield_estimate: 8, health_notes: 'ok', reminders: [] };

const renderPage = () => render(<MemoryRouter><AdminCattleCare /></MemoryRouter>);

describe('admin cattle care fixes', () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.getFarmers.mockResolvedValue([farmer]);
    api.getCattle.mockResolvedValue([cow]);
    api.getReminders.mockResolvedValue([]);
    api.getReminderTemplates.mockResolvedValue([]);
  });

  it('shows an error instead of an empty herd when the herd cannot be loaded', async () => {
    api.getCattle.mockRejectedValue(Object.assign(new Error('Request failed (500)'), { status: 500 }));
    renderPage();
    expect(await screen.findByText(/herd list could not be loaded: Request failed \(500\)/)).toBeInTheDocument();
    expect(screen.getByText(/Could not load cattle herd/)).toBeInTheDocument();
    expect(screen.queryByText('No cattle registered yet.')).toBeNull();
    expect(screen.queryByText(/Could not load farmers/)).toBeNull(); // the other lists still loaded
  });

  it('registers an animal only once however often Save is pressed', async () => {
    let finish;
    api.createCattle.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    renderPage();
    await screen.findByText('KA-1');
    fireEvent.click(screen.getByText('Add Cattle'));
    fireEvent.change(screen.getByPlaceholderText('e.g. KA-14-GIR-12'), { target: { value: 'KA-99' } });
    fireEvent.change(screen.getByPlaceholderText('e.g. Kaveri'), { target: { value: 'Kaveri' } });
    const save = screen.getByText('Register Animal in Database');
    fireEvent.click(save);
    fireEvent.click(save);
    fireEvent.click(save);
    await waitFor(() => expect(screen.getByText('Registering...')).toBeInTheDocument());
    expect(api.createCattle).toHaveBeenCalledTimes(1);
    finish(cow);
    await waitFor(() => expect(api.getCattle).toHaveBeenCalledTimes(2));
  });

  it('schedules a reminder only once and offers only that farmer\'s animals', async () => {
    let finish;
    api.createReminder.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    api.getCattle.mockResolvedValue([cow, { ...cow, id: 6, farmer_id: 2, name: 'Other', tag_number: 'KA-2' }]);
    renderPage();
    await screen.findByText('KA-1');
    fireEvent.click(screen.getByText('Schedule Health Reminder'));
    expect(screen.getByRole('option', { name: 'Ganga (KA-1)' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'Other (KA-2)' })).toBeNull();
    fireEvent.change(screen.getByPlaceholderText('e.g. FMD Booster Dose'), { target: { value: 'FMD' } });
    const submit = screen.getByText('Schedule & Notify Farmer');
    fireEvent.click(submit);
    fireEvent.click(submit);
    expect(api.createReminder).toHaveBeenCalledTimes(1);
    expect(api.createReminder.mock.calls[0][0]).toMatchObject({ farmer_id: 1, cattle_id: null, title: 'FMD' });
    finish({});
  });

  it('sends an emptied age as null and emptied notes as an empty string (clears them)', async () => {
    api.updateCattle.mockResolvedValue(cow);
    renderPage();
    fireEvent.click(await screen.findByText('Edit'));
    const [age] = screen.getAllByRole('spinbutton');
    fireEvent.change(age, { target: { value: '' } });
    fireEvent.change(screen.getByDisplayValue('ok'), { target: { value: '' } });
    fireEvent.click(screen.getByText('Save Cattle Changes'));
    await waitFor(() => expect(api.updateCattle).toHaveBeenCalledTimes(1));
    expect(api.updateCattle.mock.calls[0][1]).toMatchObject({ age_years: null, health_notes: '' });
  });

  it('numberOrNull keeps 0 and turns empty input into null', () => {
    expect(numberOrNull('')).toBeNull();
    expect(numberOrNull('0')).toBe(0);
    expect(numberOrNull('4.5')).toBe(4.5);
    expect(numberOrNull('abc')).toBeNull();
  });
});
