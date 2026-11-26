import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../../services/api';
import { PlusIcon, SearchIcon } from '../../components/Icons';
import { STATUS_META, summarizeSettlements } from '../../lib/paymentStatus';
import { SettlementsTable, StatusFilterBar } from './payments/SettlementsTable';
import { StatusChangeModal } from './payments/StatusChangeModal';
import { GenerateSettlementModal } from './payments/GenerateSettlementModal';
import { StatusHistory } from './payments/StatusHistory';
import { Modal } from '../../components/Modal';

export function AdminPayments() {
  const [farmers, setFarmers] = useState([]);
  const [settlements, setSettlements] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [isGenerateOpen, setIsGenerateOpen] = useState(false);
  const [action, setAction] = useState(null); // { settlement, target } ; target null = history only
  const [banner, setBanner] = useState('');

  const loadData = async () => {
    try {
      const [fList, sList] = await Promise.all([api.getFarmers(), api.getSettlements()]);
      setFarmers(fList);
      setSettlements(sList);
      setLoadError('');
    } catch (e) {
      setLoadError(e.message || 'Could not load settlements.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadData(); }, []);

  const summary = useMemo(() => summarizeSettlements(settlements), [settlements]);
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return settlements.filter((s) => (filter === 'all' || s.status === filter)
      && (!q || [s.farmer_name, s.farmer_uid, s.reference_no, `#${s.id}`].some((v) => (v || '').toLowerCase().includes(q))));
  }, [settlements, filter, search]);

  const handleGenerate = async (payload) => {
    const created = await api.createSettlement(payload);
    setIsGenerateOpen(false);
    setBanner(`Bill #${created.id} generated for ${created.farmer_name}: ${created.total_litres} L, now Pending payment.`);
    await loadData();
  };

  const handleStatusChange = async (payload) => {
    const updated = await api.updateSettlement(action.settlement.id, payload);
    setAction(null);
    setBanner(`Bill #${updated.id} is now "${STATUS_META[updated.status]?.label || updated.status}". ${updated.farmer_name} has been notified.`);
    await loadData();
  };

  return (
    <div style={{ animation: 'fadeIn 0.2s ease' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
        <div>
          <h1 style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--primary)' }}>Milk Payments & Bill Settlements</h1>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>
            Generate milk bills, then track each one: pending payment, on hold, failed, paid or cancelled.
          </p>
        </div>
        <button onClick={() => setIsGenerateOpen(true)} className="btn btn-primary touch-target">
          <PlusIcon size={18} />
          <span>Generate Bill</span>
        </button>
      </div>

      {banner && (
        <div role="status" style={{ padding: '0.8rem 1rem', backgroundColor: 'var(--status-settled-bg)', color: 'var(--status-settled)', borderRadius: 8, marginBottom: '1rem', fontWeight: 600, display: 'flex', justifyContent: 'space-between', gap: '0.75rem' }}>
          <span>{banner}</span>
          <button onClick={() => setBanner('')} aria-label="Dismiss" style={{ color: 'inherit', fontWeight: 800 }}>×</button>
        </div>
      )}
      {loadError && (
        <div role="alert" style={{ padding: '0.8rem 1rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 8, marginBottom: '1rem', fontWeight: 600 }}>
          {loadError}
        </div>
      )}

      <div className="card">
        <StatusFilterBar summary={summary} active={filter} onChange={setFilter} />
        <div style={{ position: 'relative', marginBottom: '0.85rem', maxWidth: 420 }}>
          <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }}><SearchIcon size={16} /></span>
          <input className="form-input" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="Search farmer, UID, bill # or reference" aria-label="Search settlements" style={{ paddingLeft: 36 }} />
        </div>
        {loading ? <p style={{ color: 'var(--text-muted)' }}>Loading settlements…</p>
          : <SettlementsTable settlements={visible} onChooseAction={(settlement, target) => setAction({ settlement, target })} />}
      </div>

      <GenerateSettlementModal isOpen={isGenerateOpen} onClose={() => setIsGenerateOpen(false)} farmers={farmers} onGenerate={handleGenerate} />

      {action && action.target && (
        <StatusChangeModal settlement={action.settlement} target={action.target} onClose={() => setAction(null)} onSubmit={handleStatusChange} />
      )}
      {action && !action.target && (
        <Modal isOpen onClose={() => setAction(null)} title={`Settlement #${action.settlement.id} — ${action.settlement.farmer_name}`}>
          <p style={{ fontSize: '0.86rem', marginTop: 0 }}>
            This bill is <strong>{STATUS_META[action.settlement.status]?.label}</strong> and can no longer be changed.
            {action.settlement.status_note ? ` Note: ${action.settlement.status_note}` : ''}
          </p>
          <StatusHistory history={action.settlement.history} />
        </Modal>
      )}
    </div>
  );
}
