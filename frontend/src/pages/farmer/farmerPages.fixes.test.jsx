// Farmer pages: scheme details use the API field names, notifications are marked read on the server,
// and the assistant explains an over-long question instead of a generic failure.
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../../services/api', () => ({
  api: {
    getNotifications: vi.fn(),
    getAnnouncements: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    markNotificationRead: vi.fn(),
    getAssistantSuggestions: vi.fn(),
    chatAssistant: vi.fn(),
  },
  UNAUTHORIZED_EVENT: 'dairysathi:unauthorized',
}));

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ user: { role: 'farmer', id: 1, name: 'Basavaraj' }, role: 'farmer', language: 'en', setLanguage: () => {}, logout: () => {} }),
}));

import { api } from '../../services/api';
import { FarmerNotifications } from './FarmerNotifications';
import { FarmerAssistant, MAX_QUESTION_CHARS } from './FarmerAssistant';

const scheme = {
  id: 1, cooperative_id: 1, title: 'Pashu Bhagya', title_kn: null, content: '50% subsidy\n\nEligibility: small farmers',
  content_kn: null, category: 'subsidy', target_audience: 'all', target_village: null, target_farmer_id: null,
  is_published: true, publish_date: '2026-11-01', expiry_date: '2026-12-01', sms_notify: true,
  official_link: 'https://ahvs.karnataka.gov.in', contact_info: 'Society Secretary',
};
const note = (id, isRead, farmerId = null) => ({
  id, cooperative_id: 1, farmer_id: farmerId, title: `Notice ${id}`, title_kn: null, message: 'Body', message_kn: null,
  category: 'announcement', is_read: isRead, created_at: '2026-11-20T08:00:00',
});

describe('FarmerNotifications', () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.getAnnouncements.mockResolvedValue([scheme]);
    api.getNotifications.mockResolvedValue([note(1, false), note(2, false, 1)]);
  });

  it('shows expiry, contact and official link from the API fields', async () => {
    render(<MemoryRouter><FarmerNotifications /></MemoryRouter>);
    expect(await screen.findByText('Pashu Bhagya')).toBeInTheDocument();
    const expected = new Date(2026, 11, 1).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
    expect(screen.getByText(/Valid until:/)).toHaveTextContent(expected); // same calendar day, no UTC shift
    expect(screen.getByText('Society Secretary')).toBeInTheDocument();
    expect(screen.getByText('View Official Notice →').closest('a')).toHaveAttribute('href', 'https://ahvs.karnataka.gov.in');
  });

  it('never renders a non-web link', async () => {
    api.getAnnouncements.mockResolvedValue([{ ...scheme, official_link: 'javascript:alert(1)' }]);
    render(<MemoryRouter><FarmerNotifications /></MemoryRouter>);
    await screen.findByText('Pashu Bhagya');
    expect(screen.queryByText('View Official Notice →')).toBeNull();
  });

  it('marks one notice read on the server and reloads the real state after "mark all read"', async () => {
    api.markNotificationRead.mockResolvedValue({ status: 'success' });
    api.markAllNotificationsRead.mockResolvedValue({ status: 'success' });
    render(<MemoryRouter><FarmerNotifications /></MemoryRouter>);
    fireEvent.click(await screen.findByText('My Alerts & SMS'));
    fireEvent.click(screen.getByText('Notice 1'));
    await waitFor(() => expect(api.markNotificationRead).toHaveBeenCalledWith(1));

    api.getNotifications.mockResolvedValue([note(1, true), note(2, true, 1)]);
    fireEvent.click(screen.getByText('Mark all read'));
    await waitFor(() => expect(api.markAllNotificationsRead).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.getNotifications).toHaveBeenCalledTimes(2));
  });
});

describe('FarmerAssistant', () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.getAssistantSuggestions.mockResolvedValue([]);
  });

  it('limits the question length and explains a rejected long question', async () => {
    api.chatAssistant.mockRejectedValue(Object.assign(new Error('message: String should have at most 1000 characters'), { status: 422 }));
    render(<MemoryRouter><FarmerAssistant /></MemoryRouter>);
    const input = await screen.findByLabelText('Type your question');
    expect(input).toHaveAttribute('maxLength', String(MAX_QUESTION_CHARS));
    fireEvent.change(input, { target: { value: 'How much feed?' } });
    fireEvent.click(screen.getByLabelText('Send message'));
    expect(await screen.findByText(/Your question is too long/)).toBeInTheDocument();
  });
});
