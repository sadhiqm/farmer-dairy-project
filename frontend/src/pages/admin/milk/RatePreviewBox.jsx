import React from 'react';

// Live estimate using the rate rule effective on the SELECTED collection date.
export function RatePreviewBox({ rateRule, rateStatus, rateError, onRetry, collectionDate, previewRate, previewAmount }) {
  let note = null;
  if (rateStatus === 'loading') note = `Loading the rate rule for ${collectionDate}…`;
  else if (rateStatus === 'none') note = `No rate rule is in effect on ${collectionDate}. Configure one in Rate Rules before saving.`;
  else if (rateStatus === 'invalid') note = 'Choose a valid collection date to see the rate.';
  else if (rateStatus === 'error') note = rateError || 'Could not load the rate rule for this date.';

  return (
    <div style={{
      padding: '0.85rem 1rem',
      backgroundColor: 'var(--primary-light)',
      borderRadius: 'var(--radius-sm)',
      marginBottom: '1rem'
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
        <div>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', display: 'block' }}>
            {rateRule?.calculation_method === 'flat_rate' ? 'Configured Flat Rate' : 'Calculated Quality Rate'}
          </span>
          <strong data-testid="preview-rate" style={{ fontSize: '1.15rem', color: 'var(--primary)' }}>
            {previewRate === null ? '₹— / L' : `₹${previewRate.toFixed(2)} / L`}
          </strong>
        </div>
        <div style={{ textAlign: 'right' }}>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', display: 'block' }}>
            Estimated Milk Value (Live)
          </span>
          <strong data-testid="preview-amount" style={{ fontSize: '1.35rem', color: 'var(--primary)' }}>
            {previewAmount === null ? '₹—' : `₹${previewAmount.toFixed(2)}`}
          </strong>
        </div>
      </div>
      {rateRule && rateStatus === 'ok' && (
        <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: '0.4rem' }}>
          Rule for {collectionDate}: <strong>{rateRule.rule_name}</strong>{rateRule.version ? ` (v${rateRule.version})` : ''}
        </div>
      )}
      {note && (
        <div style={{ fontSize: '0.78rem', marginTop: '0.4rem', fontWeight: 600, color: rateStatus === 'loading' ? 'var(--text-muted)' : 'var(--status-overdue)', display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <span>{note}</span>
          {rateStatus === 'error' && onRetry && (
            <button type="button" onClick={onRetry} className="btn btn-outline" style={{ minHeight: 28, padding: '0.1rem 0.5rem', fontSize: '0.74rem' }}>
              Retry
            </button>
          )}
        </div>
      )}
    </div>
  );
}
