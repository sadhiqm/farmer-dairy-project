// One-click demo logins carry the seeded demo credentials: only in dev builds or when explicitly enabled.
import { describe, it, expect } from 'vitest';
import { showDemoLogins } from './LandingPage';

describe('showDemoLogins', () => {
  it('is off in a production build unless VITE_SHOW_DEMO_LOGINS is "true"', () => {
    expect(showDemoLogins({ DEV: false, PROD: true })).toBe(false);
    expect(showDemoLogins({ DEV: false, VITE_SHOW_DEMO_LOGINS: 'false' })).toBe(false);
    expect(showDemoLogins({ DEV: false, VITE_SHOW_DEMO_LOGINS: '1' })).toBe(false);
    expect(showDemoLogins({ DEV: false, VITE_SHOW_DEMO_LOGINS: 'true' })).toBe(true);
  });
  it('is on in development', () => {
    expect(showDemoLogins({ DEV: true })).toBe(true);
  });
});
