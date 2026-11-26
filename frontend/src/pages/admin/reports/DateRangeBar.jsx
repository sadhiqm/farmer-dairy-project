import React from 'react';
import { CalendarIcon } from '../../../components/Icons';
import { PRESETS, formatDate } from './reportUtils';

// Preset chips (This month / Last month / Last 7 days / Custom) plus start/end inputs for Custom.
export function DateRangeBar({ preset, range, error, loading, onPreset, onCustomChange }) {
  return (
    <div className="card" style={{ marginBottom: '1.5rem', padding: '1.25rem' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem' }}>
        <h3 style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--primary)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <CalendarIcon size={20} />
          <span>Report period</span>
        </h3>
        <span style={{ fontSize: '0.88rem', color: 'var(--text-muted)', fontWeight: 600 }} aria-live="polite">
          {error ? 'Invalid period' : `${formatDate(range.start)} – ${formatDate(range.end)}`}
          {loading && !error ? ' · Loading…' : ''}
        </span>
      </div>

      <div role="group" aria-label="Report period presets" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
        {PRESETS.map((p) => {
          const active = p.id === preset;
          return (
            <button
              key={p.id}
              type="button"
              aria-pressed={active}
              onClick={() => onPreset(p.id)}
              className={`btn ${active ? 'btn-primary' : 'btn-outline'}`}
              style={{ minHeight: 40, padding: '0.45rem 1rem', fontSize: '0.88rem' }}
            >
              {p.label}
            </button>
          );
        })}
      </div>

      {preset === 'custom' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(220px, 100%), 1fr))', gap: '1rem', marginTop: '1rem' }}>
          <div>
            <label className="form-label" htmlFor="report-start">Start date</label>
            <input
              id="report-start"
              type="date"
              className="form-input"
              value={range.start}
              max={range.end || undefined}
              onChange={(e) => onCustomChange({ ...range, start: e.target.value })}
            />
          </div>
          <div>
            <label className="form-label" htmlFor="report-end">End date</label>
            <input
              id="report-end"
              type="date"
              className="form-input"
              value={range.end}
              min={range.start || undefined}
              onChange={(e) => onCustomChange({ ...range, end: e.target.value })}
            />
          </div>
        </div>
      )}

      {error && (
        <div role="alert" style={{ marginTop: '0.85rem', padding: '0.65rem 0.9rem', borderRadius: 8, backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', fontSize: '0.88rem', fontWeight: 600 }}>
          {error}
        </div>
      )}
    </div>
  );
}
