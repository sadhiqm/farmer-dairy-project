import React from 'react';
import { formatINR } from '../../../lib/paymentStatus';
import { PAYMENT_STATUS_FILTERS, isRemovedRecord, paymentStatusLabel } from './milkUtils';

const filterInput = { minHeight: 36, padding: '0.35rem 0.5rem', fontSize: '0.82rem' };
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
const litres = (v) => `${num(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })} L`;

function SummaryCard({ label, value, hint }) {
  return (
    <div style={{ padding: '0.65rem 0.85rem', backgroundColor: 'var(--bg-page)', borderRadius: 8, minWidth: 0 }}>
      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'uppercase' }}>{label}</div>
      <div style={{ fontSize: '1.1rem', fontWeight: 800, color: 'var(--primary)', overflowWrap: 'anywhere' }}>{value}</div>
      {hint && <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{hint}</div>}
    </div>
  );
}

// Milk history: filters, totals and paging all run on the server (GET /milk and GET /milk/summary
// with identical filters), so every record is reachable and the totals match the filtered set.
export function CollectionsTable({ history, handleOpenCorrection }) {
  const {
    historySearch, setHistorySearch,
    filterStartDate, setFilterStartDate, filterEndDate, setFilterEndDate,
    filterSession, setFilterSession, filterStatus, setFilterStatus,
    clearFilters, hasFilters, rangeError,
    items, summary, summaryError, hasMore, loading, loadingMore, error, loadMore,
  } = history;

  const total = typeof summary?.total_records === 'number' ? summary.total_records : null;

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h3 style={{ fontSize: '1.2rem', fontWeight: 700, color: 'var(--primary)' }}>
            Milk Collection History & Audit Log
          </h3>
          <span data-testid="history-count" style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
            {loading ? 'Loading records…'
              : total !== null ? `Showing ${items.length} of ${total} record${total === 1 ? '' : 's'}${hasFilters ? ' matching the filters' : ''}`
                : `Showing ${items.length} record${items.length === 1 ? '' : 's'}`}
          </span>
        </div>

        {/* Filter Bar */}
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            type="search"
            placeholder="Search farmer name, UID or phone..."
            aria-label="Search history by farmer"
            value={historySearch}
            onChange={(e) => setHistorySearch(e.target.value)}
            className="form-input"
            style={{ ...filterInput, padding: '0.35rem 0.65rem', width: 200 }}
          />
          <input
            type="date"
            value={filterStartDate}
            max={filterEndDate || undefined}
            onChange={(e) => setFilterStartDate(e.target.value)}
            className="form-input"
            title="Start Date"
            aria-label="History start date"
            style={{ ...filterInput, width: 140 }}
          />
          <input
            type="date"
            value={filterEndDate}
            min={filterStartDate || undefined}
            onChange={(e) => setFilterEndDate(e.target.value)}
            className="form-input"
            title="End Date"
            aria-label="History end date"
            style={{ ...filterInput, width: 140 }}
          />
          <select
            value={filterSession}
            onChange={(e) => setFilterSession(e.target.value)}
            className="form-input"
            aria-label="History session"
            style={{ ...filterInput, width: 120 }}
          >
            <option value="all">All Sessions</option>
            <option value="morning">Morning</option>
            <option value="evening">Evening</option>
          </select>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="form-input"
            aria-label="History payment status"
            style={{ ...filterInput, width: 190 }}
          >
            {PAYMENT_STATUS_FILTERS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          {hasFilters && (
            <button type="button" onClick={clearFilters} className="btn btn-outline" style={{ ...filterInput, padding: '0.25rem 0.7rem' }}>
              Clear filters
            </button>
          )}
        </div>
      </div>

      {rangeError && (
        <div style={{ padding: '0.6rem 0.85rem', backgroundColor: 'var(--status-pending-bg)', color: 'var(--status-pending)', borderRadius: 6, marginBottom: '0.75rem', fontSize: '0.85rem', fontWeight: 600 }}>
          {rangeError}
        </div>
      )}
      {error && (
        <div style={{ padding: '0.6rem 0.85rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '0.75rem', fontSize: '0.85rem', fontWeight: 600 }}>
          {error}
        </div>
      )}

      {/* Totals for the whole filtered set (server-side) */}
      <div data-testid="history-summary" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(170px, 100%), 1fr))', gap: '0.6rem', marginBottom: '1rem' }}>
        <SummaryCard label="Records" value={total ?? '—'} hint={hasFilters ? 'Matching the filters' : 'All records'} />
        <SummaryCard
          label="Total volume"
          value={summary ? litres(summary.total_litres) : '—'}
          hint={summary ? `Morning ${litres(summary.morning_litres)} · Evening ${litres(summary.evening_litres)}` : summaryError || null}
        />
        <SummaryCard label="Total milk value" value={summary ? formatINR(summary.total_amount) : '—'} />
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem' }}>
          <thead>
            <tr style={{ borderBottom: '2px solid var(--border)', textAlign: 'left', color: 'var(--text-muted)' }}>
              <th style={{ padding: '0.65rem' }}>Date & Session</th>
              <th style={{ padding: '0.65rem' }}>Farmer</th>
              <th style={{ padding: '0.65rem' }}>Qty (L)</th>
              <th style={{ padding: '0.65rem' }}>Fat / SNF %</th>
              <th style={{ padding: '0.65rem' }}>Rate</th>
              <th style={{ padding: '0.65rem' }}>Amount</th>
              <th style={{ padding: '0.65rem' }}>Status</th>
              <th style={{ padding: '0.65rem' }}>Audit Trail</th>
              <th style={{ padding: '0.65rem' }}>Action</th>
            </tr>
          </thead>
          <tbody>
            {!loading && items.length === 0 ? (
              <tr>
                <td colSpan="9" style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                  {hasFilters
                    ? 'No milk collections match these filters.'
                    : 'No milk collections recorded yet. Use the form above to record collection.'}
                </td>
              </tr>
            ) : (
              items.map((c) => {
                const hasAudit = Array.isArray(c.audits) && c.audits.length > 0;
                const removed = isRemovedRecord(c);
                return (
                  <tr key={c.id} style={{ borderBottom: '1px solid var(--border)', ...(removed ? { opacity: 0.6 } : {}) }}>
                    <td style={{ padding: '0.65rem' }}>
                      <strong>{c.collection_date}</strong> ({c.session})
                    </td>
                    <td style={{ padding: '0.65rem' }}>
                      {c.farmer_name} <span style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>({c.farmer_uid})</span>
                    </td>
                    <td style={{ padding: '0.65rem', fontWeight: 700, color: 'var(--primary)' }}>
                      {c.quantity_litres} L
                    </td>
                    <td style={{ padding: '0.65rem' }}>
                      {c.fat_percentage ? `${c.fat_percentage}%` : '-'} / {c.snf_percentage ? `${c.snf_percentage}%` : '-'}
                    </td>
                    <td style={{ padding: '0.65rem' }}>₹{num(c.rate_per_litre).toFixed(2)}</td>
                    <td style={{ padding: '0.65rem', fontWeight: 700 }}>₹{num(c.total_amount).toFixed(2)}</td>
                    <td style={{ padding: '0.65rem' }}>
                      <span className={`badge badge-${removed ? 'overdue' : c.payment_status}`}>
                        {paymentStatusLabel(c)}
                      </span>
                    </td>
                    <td style={{ padding: '0.65rem' }}>
                      {hasAudit ? (
                        <span style={{ fontSize: '0.78rem', color: 'var(--status-pending)', fontWeight: 600 }}>
                          Adjusted: {c.audits[c.audits.length - 1].reason}
                        </span>
                      ) : (
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>Original</span>
                      )}
                    </td>
                    <td style={{ padding: '0.65rem' }}>
                      {!removed && (
                        <button
                          onClick={() => handleOpenCorrection(c)}
                          className="btn btn-outline touch-target"
                          style={{ minHeight: 32, padding: '0.25rem 0.6rem', fontSize: '0.78rem' }}
                        >
                          Correct
                        </button>
                      )}
                    </td>
                  </tr>
                );
              }))}
          </tbody>
        </table>
      </div>

      {hasMore && (
        <div style={{ textAlign: 'center', marginTop: '1rem' }}>
          <button type="button" onClick={loadMore} disabled={loadingMore} className="btn btn-outline touch-target" style={{ minWidth: 200 }}>
            {loadingMore ? 'Loading…' : 'Load more records'}
          </button>
        </div>
      )}
    </div>
  );
}
