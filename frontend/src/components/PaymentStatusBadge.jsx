import React from 'react';
import { STATUS_META } from '../lib/paymentStatus';

export function PaymentStatusBadge({ status, language = 'en', size = 'md' }) {
  const meta = STATUS_META[status] || { label: status, labelKn: status, bg: '#F3F4F6', color: '#374151', border: '#D1D5DB' };
  return (
    <span
      data-status={status}
      style={{
        display: 'inline-block',
        padding: size === 'sm' ? '0.12rem 0.5rem' : '0.2rem 0.65rem',
        borderRadius: 999,
        fontSize: size === 'sm' ? '0.7rem' : '0.76rem',
        fontWeight: 700,
        whiteSpace: 'nowrap',
        backgroundColor: meta.bg,
        color: meta.color,
        border: `1px solid ${meta.border}`,
      }}
    >
      {language === 'kn' ? meta.labelKn : meta.label}
    </span>
  );
}
