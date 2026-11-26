import React from 'react';
import { MilkIcon } from '../../../components/Icons';

export function EmptyState({ title = 'No collections in this period', hint = 'Pick another period, or record milk in Milk Collection.' }) {
  return (
    <div style={{ textAlign: 'center', padding: '2.5rem 1rem', color: 'var(--text-muted)' }}>
      <div style={{ display: 'inline-flex', width: 56, height: 56, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: 'var(--primary-light)', color: 'var(--primary)', marginBottom: '0.75rem' }}>
        <MilkIcon size={28} />
      </div>
      <div style={{ fontWeight: 700, color: 'var(--text-main)', fontSize: '1rem' }}>{title}</div>
      <div style={{ fontSize: '0.85rem', marginTop: '0.25rem' }}>{hint}</div>
    </div>
  );
}
