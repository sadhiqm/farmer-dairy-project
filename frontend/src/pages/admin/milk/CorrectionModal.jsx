import React from 'react';
import { Modal } from '../../../components/Modal';
import { MILK_LIMITS } from './milkUtils';

const { quantity: QTY, fat: FAT, snf: SNF, reasonMax } = MILK_LIMITS;

export function CorrectionModal({ correction }) {
  const {
    editingRecord, closeCorrection, correctError, handleSaveCorrection,
    correctQty, setCorrectQty, correctFat, setCorrectFat,
    correctSnf, setCorrectSnf, correctReason, setCorrectReason, isCorrecting,
    voidOpen, openVoid, cancelVoid, voidReason, setVoidReason, isVoiding, handleVoid,
  } = correction;
  if (!editingRecord) return null;

  const busy = isCorrecting || isVoiding;
  const isPending = editingRecord.payment_status === 'pending';

  return (
    <Modal
      isOpen
      onClose={closeCorrection}
      title={`Correct Milk Record #${editingRecord.id}`}
    >
      {correctError && (
        <div role="alert" style={{ padding: '0.75rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '1rem', fontWeight: 600 }}>
          {correctError}
        </div>
      )}

      <div style={{ padding: '0.75rem', backgroundColor: 'var(--bg-page)', borderRadius: 6, marginBottom: '1rem', fontSize: '0.85rem' }}>
        Farmer: <strong>{editingRecord.farmer_name}</strong> ({editingRecord.farmer_uid})<br />
        Date & Session: <strong>{editingRecord.collection_date} ({String(editingRecord.session).toUpperCase()})</strong><br />
        Original: <strong>{editingRecord.quantity_litres}L</strong> (₹{Number(editingRecord.total_amount).toFixed(2)})
        {!isPending && (
          <span style={{ display: 'block', marginTop: '0.35rem', color: 'var(--status-pending)', fontWeight: 600 }}>
            This record is already on a bill ({editingRecord.payment_status}); the server will refuse changes to it.
          </span>
        )}
      </div>

      <form onSubmit={handleSaveCorrection}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '0.5rem' }}>
          <div className="form-group">
            <label className="form-label" htmlFor="corr-qty">New Qty (L) *</label>
            <input
              id="corr-qty"
              type="number"
              step="0.01"
              min={QTY.min}
              max={QTY.max}
              className="form-input"
              value={correctQty}
              onChange={(e) => setCorrectQty(e.target.value)}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="corr-fat">Fat %</label>
            <input
              id="corr-fat"
              type="number"
              step="0.01"
              min={FAT.min}
              max={FAT.max}
              className="form-input"
              value={correctFat}
              onChange={(e) => setCorrectFat(e.target.value)}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="corr-snf">SNF %</label>
            <input
              id="corr-snf"
              type="number"
              step="0.01"
              min={SNF.min}
              max={SNF.max}
              className="form-input"
              value={correctSnf}
              onChange={(e) => setCorrectSnf(e.target.value)}
            />
          </div>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="corr-reason">Audit Correction Reason (Mandatory) *</label>
          <textarea
            id="corr-reason"
            className="form-input"
            rows="3"
            required
            maxLength={reasonMax}
            placeholder="e.g. Weighing scale tare adjustment or clerical keying correction"
            value={correctReason}
            onChange={(e) => setCorrectReason(e.target.value)}
          />
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            This explanation will be permanently recorded in the audit trail and visible to the farmer. ({correctReason.length}/{reasonMax})
          </span>
        </div>

        <button
          type="submit"
          disabled={busy}
          className="btn btn-primary"
          style={{ width: '100%', minHeight: 48, fontWeight: 700 }}
        >
          {isCorrecting ? "Applying Correction..." : "Apply Correction & Sync Farmer Portal"}
        </button>
      </form>

      {/* Removing a wrong entry: only while it is not billed yet */}
      {isPending && (
        <div style={{ marginTop: '1.25rem', paddingTop: '1rem', borderTop: '1px dashed var(--border)' }}>
          {!voidOpen ? (
            <button
              type="button"
              onClick={openVoid}
              disabled={busy}
              className="btn btn-outline"
              style={{ width: '100%', minHeight: 44, color: '#B91C1C', borderColor: '#FCA5A5' }}
            >
              Remove this entry
            </button>
          ) : (
            <div style={{ padding: '0.85rem', borderRadius: 8, backgroundColor: 'var(--status-overdue-bg)' }}>
              <p style={{ fontSize: '0.85rem', marginTop: 0, color: 'var(--status-overdue)', fontWeight: 600 }}>
                Remove the {editingRecord.session} entry of {editingRecord.quantity_litres} L for {editingRecord.farmer_name} on {editingRecord.collection_date}?
                It disappears from the farmer's passbook; the removal and your reason are kept in the audit log.
              </p>
              <label className="form-label" htmlFor="void-reason">Reason for removal *</label>
              <textarea
                id="void-reason"
                className="form-input"
                rows="2"
                maxLength={reasonMax}
                placeholder="e.g. Entered for the wrong farmer"
                value={voidReason}
                onChange={(e) => setVoidReason(e.target.value)}
              />
              <div style={{ display: 'flex', gap: '0.6rem', marginTop: '0.6rem', flexWrap: 'wrap' }}>
                <button type="button" onClick={cancelVoid} disabled={isVoiding} className="btn btn-outline" style={{ flex: '1 1 120px', minHeight: 44 }}>
                  Keep entry
                </button>
                <button
                  type="button"
                  onClick={handleVoid}
                  disabled={busy || voidReason.trim().length < MILK_LIMITS.reasonMin}
                  className="btn btn-primary"
                  style={{ flex: '2 1 180px', minHeight: 44, backgroundColor: '#B91C1C', borderColor: '#B91C1C', opacity: busy || voidReason.trim().length < MILK_LIMITS.reasonMin ? 0.55 : 1 }}
                >
                  {isVoiding ? 'Removing…' : 'Confirm removal'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
