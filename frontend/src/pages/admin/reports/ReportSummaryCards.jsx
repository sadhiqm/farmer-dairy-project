import React from 'react';
import { MilkIcon, TrendingUpIcon, CheckCircleIcon, ShieldCheckIcon, AlertTriangleIcon, UsersIcon, InfoIcon } from '../../../components/Icons';
import { formatLitres, formatMoney, formatPct } from './reportUtils';

function SummaryCard({ icon: Icon, label, value, hint, color = 'var(--text-main)', tint = 'var(--primary-light)', accent }) {
  return (
    <div className="card" style={{ display: 'flex', alignItems: 'center', gap: '1rem', ...(accent ? { borderLeft: `4px solid ${accent}` } : {}) }}>
      <div style={{ width: 48, height: 48, flexShrink: 0, borderRadius: 12, backgroundColor: tint, color, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Icon size={24} />
      </div>
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'uppercase' }}>{label}</div>
        <div style={{ fontSize: '1.45rem', fontWeight: 800, color, overflowWrap: 'anywhere' }}>{value}</div>
        {hint && <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>{hint}</div>}
      </div>
    </div>
  );
}

// Headline numbers for the selected period, taken from the server-side report totals.
export function ReportSummaryCards({ farmerTotals = {}, collectionTotals = {} }) {
  const days = collectionTotals.days_with_collection || 0;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(220px, 100%), 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
      <SummaryCard
        icon={MilkIcon}
        label="Milk collected"
        value={formatLitres(collectionTotals.total_litres)}
        hint={`${days} collection day${days === 1 ? '' : 's'} · avg ${formatLitres(collectionTotals.avg_daily_litres)}/day`}
        color="var(--primary)"
      />
      <SummaryCard
        icon={TrendingUpIcon}
        label="Milk value"
        value={formatMoney(farmerTotals.milk_value)}
        hint={`${collectionTotals.entries || 0} entries recorded`}
      />
      <SummaryCard
        icon={CheckCircleIcon}
        label="Paid to farmers"
        value={formatMoney(farmerTotals.paid_amount)}
        hint="Settled payments"
        color="var(--status-settled)"
        tint="var(--status-settled-bg)"
        accent="var(--status-settled)"
      />
      <SummaryCard
        icon={ShieldCheckIcon}
        label="Approved, awaiting payment"
        value={formatMoney(farmerTotals.approved_amount)}
        hint="Billed, not yet disbursed"
        color="var(--status-approved)"
        tint="var(--status-approved-bg)"
        accent="var(--status-approved)"
      />
      <SummaryCard
        icon={AlertTriangleIcon}
        label="Pending (not billed)"
        value={formatMoney(farmerTotals.pending_amount)}
        hint="Generate settlements in Payments"
        color="var(--status-pending)"
        tint="var(--status-pending-bg)"
        accent="var(--status-pending)"
      />
      <SummaryCard
        icon={UsersIcon}
        label="Active farmers"
        value={farmerTotals.farmers || 0}
        hint="Supplied milk in this period"
      />
      <SummaryCard
        icon={InfoIcon}
        label="Avg fat / SNF"
        value={`${formatPct(collectionTotals.avg_fat)} / ${formatPct(collectionTotals.avg_snf)}`}
        hint="Average across all entries"
        color="var(--primary)"
      />
    </div>
  );
}
