// Another browser tab logging out / in must not leave this tab showing the previous user's data.
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual('../services/api');
  return { ...actual, api: { getMe: vi.fn(), logout: vi.fn(), loginAdmin: vi.fn(), loginFarmer: vi.fn(), setLanguage: vi.fn() } };
});

import { api } from '../services/api';
import { AuthProvider, useAuth, tabSync } from './AuthContext';

function Probe() {
  const { user, loading, language } = useAuth();
  return <span data-testid="state">{loading ? 'loading' : user ? `user:${user.name}` : 'anon'}|{language}</span>;
}

const admin = { role: 'admin', id: 1, name: 'Admin One' };

// What the browser fires in THIS tab when another tab changes localStorage.
function otherTabWrites(key, value) {
  if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key, newValue: value, storageArea: localStorage }));
  });
}

async function signedIn() {
  localStorage.setItem('dairysathi_user', JSON.stringify(admin));
  api.getMe.mockResolvedValue(admin);
  render(<AuthProvider><Probe /></AuthProvider>);
  await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('user:Admin One'));
}

describe('AuthProvider follows other tabs', () => {
  beforeEach(() => {
    api.getMe.mockReset();
  });

  it('signs out when another tab logs out', async () => {
    await signedIn();
    otherTabWrites('dairysathi_user', null);
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('anon'));
  });

  it('reloads when another tab signs in as someone else', async () => {
    const reload = vi.spyOn(tabSync, 'reload').mockImplementation(() => {});
    await signedIn();
    otherTabWrites('dairysathi_user', JSON.stringify({ role: 'farmer', id: 9, name: 'Farmer Nine' }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('just takes the fresher profile of the same user, and follows a language change', async () => {
    const reload = vi.spyOn(tabSync, 'reload').mockImplementation(() => {});
    await signedIn();
    otherTabWrites('dairysathi_user', JSON.stringify({ ...admin, name: 'Admin Renamed' }));
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('user:Admin Renamed'));
    otherTabWrites('dairysathi_lang', 'kn');
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('|kn'));
    expect(reload).not.toHaveBeenCalled();
  });

  it('a signed-out tab picks up a login from another tab', async () => {
    render(<AuthProvider><Probe /></AuthProvider>);
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('anon'));
    otherTabWrites('dairysathi_user', JSON.stringify(admin));
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('user:Admin One'));
  });
});
