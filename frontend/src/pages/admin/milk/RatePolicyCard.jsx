import React from 'react';

const money = (v) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(2) : '—');
const row = { display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', padding: '0.4rem 0', borderBottom: '1px solid var(--border)' };

// The rate rule that applies on the collection date currently selected in the entry form.
export function RatePolicyCard({ activeRateRule, collectionDate }) {
  const isFlat = activeRateRule?.calculation_method === 'flat_rate';
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
      <div>
        <h3 style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--primary)', marginBottom: '0.75rem' }}>
          Cooperative Pricing Policy{collectionDate ? ` for ${collectionDate}` : ''}
        </h3>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', lineHeight: 1.5, marginBottom: '1rem' }}>
          Procurement amounts are governed strictly by the cooperative's rate rules resolved on collection date.
        </p>

        {!activeRateRule ? (
          <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>No rate rule in effect on this date.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', fontSize: '0.88rem' }}>
            <div style={row}>
              <span>Rule Policy Name:</span>
              <strong>{activeRateRule.rule_name || 'Standard Quality Matrix'}</strong>
            </div>
            <div style={row}>
              <span>Calculation Method:</span>
              <strong style={{ textTransform: 'capitalize' }}>
                {isFlat ? 'Simple Flat Rate' : 'Quality Matrix (Fat + SNF)'}
              </strong>
            </div>
            {isFlat ? (
              <div style={row}>
                <span>Configured Flat Rate:</span>
                <strong>₹{money(activeRateRule.flat_rate ?? activeRateRule.base_rate)} / L</strong>
              </div>
            ) : (
              <>
                <div style={row}>
                  <span>Standard Base Rate ({activeRateRule.base_fat ?? '—'}% F / {activeRateRule.base_snf ?? '—'}% S):</span>
                  <strong>₹{money(activeRateRule.base_rate)} / L</strong>
                </div>
                <div style={row}>
                  <span>Fat Step (per 0.1% diff):</span>
                  <strong>+₹{money(activeRateRule.fat_rate_step)}</strong>
                </div>
                <div style={row}>
                  <span>SNF Step (per 0.1% diff):</span>
                  <strong>+₹{money(activeRateRule.snf_rate_step)}</strong>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      <div style={{
        marginTop: '1.5rem',
        padding: '0.75rem',
        backgroundColor: 'var(--bg-page)',
        borderRadius: 6,
        fontSize: '0.8rem',
        color: 'var(--text-muted)',
        lineHeight: 1.5
      }}>
        <strong>Automatic Farmer Sync Guarantee:</strong> All saved records persist to the shared SQL database and become immediately queryable on the authenticated farmer's mobile passbook.
      </div>
    </div>
  );
}
