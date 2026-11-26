import React from 'react';
import { AlertTriangleIcon } from '../../../components/Icons';
import { Modal } from '../../../components/Modal';

// Shows the entry that was frozen when the duplicate was detected; errors from the overwrite call
// are shown here (not behind the dialog) and the confirm button is disabled while it runs.
export function DuplicateModal({ duplicate, error, isSubmitting, onClose, onConfirm }) {
  if (!duplicate) return null;
  const { payload, farmer } = duplicate;
  return (
    <Modal
      isOpen
      onClose={isSubmitting ? () => {} : onClose}
      title="Duplicate Record Detected"
    >
      <div style={{ textAlign: 'center', marginBottom: '1.25rem' }}>
        <AlertTriangleIcon size={36} color="var(--status-pending)" style={{ margin: '0 auto 0.5rem' }} />
        <p style={{ fontSize: '0.95rem', color: 'var(--text-main)', lineHeight: 1.5 }}>
          A milk collection record already exists for <strong>{farmer?.full_name}</strong> on <strong>{payload.collection_date}</strong> ({payload.session.toUpperCase()} session).
        </p>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginTop: '0.5rem' }}>
          Cooperative ledger rules prevent accidental duplicate entries. Do you wish to overwrite this session record
          with <strong>{payload.quantity_litres} L</strong>?
        </p>
      </div>
      {error && (
        <div role="alert" style={{ padding: '0.65rem 0.8rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '0.9rem', fontSize: '0.86rem', fontWeight: 600 }}>
          {error}
        </div>
      )}
      <div style={{ display: 'flex', gap: '0.75rem' }}>
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="btn btn-outline"
          style={{ flex: 1 }}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isSubmitting}
          className="btn btn-primary"
          style={{ flex: 1, opacity: isSubmitting ? 0.6 : 1 }}
        >
          {isSubmitting ? 'Overwriting…' : 'Confirm Overwrite'}
        </button>
      </div>
    </Modal>
  );
}
