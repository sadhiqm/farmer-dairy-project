import { useState } from 'react';
import { api } from '../../../services/api';
import { parseOptionalNumber } from './rateUtils';
import { readingsError, reasonError } from './milkUtils';

const asText = (v) => (v === null || v === undefined ? '' : String(v));

// Correction of a saved milk record (with mandatory audit reason) and removal of a wrong,
// not-yet-billed entry. `onChanged(message)` is called after a successful change.
export function useCorrection({ onChanged }) {
  const [editingRecord, setEditingRecord] = useState(null);
  const [correctQty, setCorrectQty] = useState('');
  const [correctFat, setCorrectFat] = useState('');
  const [correctSnf, setCorrectSnf] = useState('');
  const [correctReason, setCorrectReason] = useState('');
  const [correctError, setCorrectError] = useState('');
  const [isCorrecting, setIsCorrecting] = useState(false);

  // "Remove this entry" (void) step
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState('');
  const [isVoiding, setIsVoiding] = useState(false);

  const busy = isCorrecting || isVoiding;

  const handleOpenCorrection = (rec) => {
    setEditingRecord(rec);
    setCorrectQty(asText(rec.quantity_litres));
    setCorrectFat(asText(rec.fat_percentage));
    setCorrectSnf(asText(rec.snf_percentage));
    setCorrectReason('');
    setCorrectError('');
    setVoidOpen(false);
    setVoidReason('');
  };

  const closeCorrection = () => {
    if (busy) return;
    setEditingRecord(null);
  };

  const handleSaveCorrection = async (e) => {
    e.preventDefault();
    if (busy) return;
    const problem = reasonError(correctReason, 'this correction')
      || readingsError({ quantity: correctQty, fat: correctFat, snf: correctSnf });
    if (problem) {
      setCorrectError(problem);
      return;
    }

    setIsCorrecting(true);
    setCorrectError('');
    try {
      const rec = editingRecord;
      await api.correctCollection(rec.id, {
        quantity_litres: parseOptionalNumber(correctQty),
        fat_percentage: parseOptionalNumber(correctFat),
        snf_percentage: parseOptionalNumber(correctSnf),
        reason: correctReason.trim()
      });
      setEditingRecord(null);
      if (onChanged) onChanged(`Record #${rec.id} corrected for ${rec.farmer_name || 'the farmer'}.`);
    } catch (err) {
      setCorrectError(err?.message || 'Failed to save correction.');
    } finally {
      setIsCorrecting(false);
    }
  };

  const openVoid = () => { setVoidOpen(true); setCorrectError(''); };
  const cancelVoid = () => { if (!isVoiding) { setVoidOpen(false); setVoidReason(''); setCorrectError(''); } };

  // Removes a pending (not billed) entry. The server answers 409 when it is billed/settled and 404
  // when it no longer exists; that message is shown in the dialog.
  const handleVoid = async () => {
    if (busy) return;
    const problem = reasonError(voidReason, 'removing this entry');
    if (problem) {
      setCorrectError(problem);
      return;
    }
    setIsVoiding(true);
    setCorrectError('');
    try {
      const rec = editingRecord;
      const res = await api.voidMilkRecord(rec.id, voidReason.trim());
      setEditingRecord(null);
      setVoidOpen(false);
      if (onChanged) {
        onChanged(res?.message || `Entry #${rec.id} (${rec.collection_date}, ${rec.session}) removed for ${rec.farmer_name || 'the farmer'}.`);
      }
    } catch (err) {
      setCorrectError(err?.message || 'Could not remove this entry.');
    } finally {
      setIsVoiding(false);
    }
  };

  return {
    editingRecord, closeCorrection,
    correctQty, setCorrectQty, correctFat, setCorrectFat,
    correctSnf, setCorrectSnf, correctReason, setCorrectReason,
    correctError, isCorrecting,
    voidOpen, openVoid, cancelVoid, voidReason, setVoidReason, isVoiding, handleVoid,
    handleOpenCorrection, handleSaveCorrection
  };
}
