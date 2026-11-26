import React from 'react';
import { AlertTriangleIcon, CheckCircleIcon } from '../../../components/Icons';

// Shows which SMS gateway the backend is using (from /api/sms/summary).
export function GatewayBanner({ smsSummary }) {
  if (!smsSummary) return null;
  const live = smsSummary.is_mock_gateway === false;
  const palette = live
    ? { bg: 'var(--status-settled-bg)', border: 'var(--status-settled)', icon: 'var(--status-settled)', text: 'var(--status-settled)' }
    : { bg: '#fffbeb', border: '#fde68a', icon: '#d97706', text: '#92400e' };

  return (
    <div style={{
      padding: '0.75rem 1.1rem',
      backgroundColor: palette.bg,
      border: `1.5px solid ${palette.border}`,
      borderRadius: 'var(--radius-sm)',
      marginBottom: '1.25rem',
      display: 'flex',
      alignItems: 'center',
      gap: '0.75rem'
    }}>
      <div style={{ color: palette.icon, flexShrink: 0 }}>
        {live ? <CheckCircleIcon size={20} /> : <AlertTriangleIcon size={20} />}
      </div>
      <div style={{ fontSize: '0.85rem', color: palette.text, minWidth: 0 }}>
        {live ? (
          <>
            <strong>Live SMS gateway: {smsSummary.gateway_provider}.</strong>
            <span style={{ display: 'block', fontSize: '0.78rem' }}>
              Messages go to real phones and are charged by the provider. Use Refresh in "SMS Delivery Queue & Jobs" to update delivered / failed status.
            </span>
          </>
        ) : (
          <>
            <strong>Gateway mode: Simulated - SMS are recorded but not sent to phones.</strong>
            <span style={{ display: 'block', fontSize: '0.78rem', color: '#b45309' }}>
              Farmer numbers are masked (e.g. <code>+91 98451 •••••</code>) and duplicates are blocked. To send real SMS, set <code>SMS_PROVIDER=twilio</code> and the <code>TWILIO_*</code> settings in <code>backend/.env</code>, then restart the backend.
            </span>
          </>
        )}
      </div>
    </div>
  );
}
