import React, { useState } from 'react';
import { RefreshCwIcon } from '../../components/Icons';
import { useMilkCollections } from './milk/useMilkCollections';
import { useMilkEntryForm } from './milk/useMilkEntryForm';
import { useCorrection } from './milk/useCorrection';
import { useMilkHistory } from './milk/useMilkHistory';
import { MilkEntryForm } from './milk/MilkEntryForm';
import { RatePolicyCard } from './milk/RatePolicyCard';
import { CollectionsTable } from './milk/CollectionsTable';
import { DuplicateModal } from './milk/DuplicateModal';
import { CorrectionModal } from './milk/CorrectionModal';

export function AdminMilkCollection() {
  const [notice, setNotice] = useState('');
  const { farmers, loadError, loadFarmers } = useMilkCollections();
  const history = useMilkHistory();

  const entry = useMilkEntryForm({
    farmers,
    onSaved: () => { history.reload(); loadFarmers(); },
  });

  const correction = useCorrection({
    onChanged: (message) => { setNotice(message); history.reload(); loadFarmers(); },
  });

  const refreshAll = () => {
    loadFarmers();
    history.reload();
    entry.reloadRate();
  };

  return (
    <div style={{ animation: 'fadeIn 0.2s ease' }}>
      <div style={{ marginBottom: '1.5rem', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h1 style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--primary)' }}>
            Milk Collection Management
          </h1>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>
            Record milk collection intake with authoritative rate calculation, duplicate prevention, and instant farmer portal synchronization
          </p>
        </div>
        <button
          onClick={refreshAll}
          className="btn btn-outline touch-target"
          style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.85rem' }}
        >
          <RefreshCwIcon size={16} />
          <span>Refresh Data</span>
        </button>
      </div>

      {loadError && (
        <div style={{ padding: '0.75rem 1rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 8, marginBottom: '1rem', fontWeight: 600 }}>
          {loadError}
        </div>
      )}
      {notice && (
        <div role="status" style={{ padding: '0.75rem 1rem', backgroundColor: 'var(--status-settled-bg)', color: 'var(--status-settled)', borderRadius: 8, marginBottom: '1rem', fontWeight: 600, display: 'flex', justifyContent: 'space-between', gap: '0.75rem' }}>
          <span>{notice}</span>
          <button onClick={() => setNotice('')} aria-label="Dismiss" style={{ color: 'inherit', fontWeight: 800 }}>×</button>
        </div>
      )}

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(min(360px, 100%), 1fr))',
        gap: '1.5rem',
        marginBottom: '2rem'
      }}>
        {/* Collection Form Card */}
        <MilkEntryForm entry={entry} />

        {/* Pricing Policy Card: the rule effective on the selected collection date */}
        <RatePolicyCard activeRateRule={entry.rateRule} collectionDate={entry.collectionDate} />
      </div>

      {/* Collection History Table & Filters (server-side filtering and paging) */}
      <CollectionsTable history={history} handleOpenCorrection={correction.handleOpenCorrection} />

      {/* Duplicate Record Confirmation Modal */}
      <DuplicateModal
        duplicate={entry.duplicate}
        error={entry.duplicateError}
        isSubmitting={entry.isSubmitting}
        onClose={entry.closeDuplicate}
        onConfirm={entry.confirmOverwrite}
      />

      {/* Record Correction / Removal Modal with Mandatory Reason */}
      <CorrectionModal correction={correction} />
    </div>
  );
}
