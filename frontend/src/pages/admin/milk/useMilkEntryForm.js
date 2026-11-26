import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { api } from '../../../services/api';
import { isISODate, todayISO } from '../../../lib/dates';
import { parseOptionalNumber, previewFor } from './rateUtils';
import {
  backdateConfirmMessage, collectionDateError, entryDateBounds, filterFarmers, isActiveFarmer,
  isDuplicateConflict, readingsError, resolveSelection,
} from './milkUtils';

export function useMilkEntryForm({ farmers, onSaved }) {
  const today = todayISO();

  // Farmer picker
  const [farmerSearch, setFarmerSearch] = useState('');
  const [chosenFarmerId, setChosenFarmerId] = useState('');

  // Form State
  const [collectionDate, setCollectionDate] = useState(() => todayISO());
  const [session, setSession] = useState('morning');
  const [quantity, setQuantity] = useState('');
  const [fat, setFat] = useState('4.0');
  const [snf, setSnf] = useState('8.5');
  const [notes, setNotes] = useState('');

  const [isSubmitting, setIsSubmitting] = useState(false);
  const submittingRef = useRef(false); // blocks a second submit before React re-renders the button
  const [formError, setFormError] = useState('');
  const [formSuccess, setFormSuccess] = useState(null);

  // Duplicate (same farmer/date/session) -> overwrite confirmation. The payload is frozen when the
  // duplicate is detected, so "Confirm overwrite" re-sends exactly what was shown in the dialog.
  const [duplicate, setDuplicate] = useState(null); // { payload, farmer }
  const [duplicateError, setDuplicateError] = useState('');

  // Rate rule effective on the selected collection date
  const [rateRule, setRateRule] = useState(null);
  const [rateStatus, setRateStatus] = useState('loading'); // loading | ok | none | error | invalid
  const [rateError, setRateError] = useState('');
  const [rateReloadKey, setRateReloadKey] = useState(0);

  // Only active farmers are offered; the search narrows that list.
  const activeFarmers = useMemo(() => farmers.filter(isActiveFarmer), [farmers]);
  const filteredFarmers = useMemo(() => filterFarmers(activeFarmers, farmerSearch), [activeFarmers, farmerSearch]);
  // What the <select> shows and what gets saved are always the same farmer.
  const selectedFarmerId = resolveSelection(filteredFarmers, chosenFarmerId);
  const selectedFarmer = useMemo(
    () => filteredFarmers.find((f) => String(f.id) === selectedFarmerId) || null,
    [filteredFarmers, selectedFarmerId]
  );
  // Remember the farmer the list fell back to, so clearing the search keeps that farmer selected.
  useEffect(() => {
    if (selectedFarmerId !== chosenFarmerId) setChosenFarmerId(selectedFarmerId);
  }, [selectedFarmerId, chosenFarmerId]);

  useEffect(() => {
    if (!isISODate(collectionDate)) {
      setRateRule(null);
      setRateStatus('invalid');
      return undefined;
    }
    let cancelled = false;
    setRateRule(null);
    setRateStatus('loading');
    setRateError('');
    api.getCurrentRate(collectionDate)
      .then((rule) => {
        if (cancelled) return;
        setRateRule(rule || null);
        setRateStatus(rule ? 'ok' : 'none');
      })
      .catch((err) => {
        if (cancelled) return;
        setRateStatus('error');
        setRateError(err?.message || 'Could not load the rate rule for this date.');
      });
    return () => { cancelled = true; };
  }, [collectionDate, rateReloadKey]);

  const reloadRate = useCallback(() => setRateReloadKey((k) => k + 1), []);

  const preview = useMemo(() => previewFor(rateRule, quantity, fat, snf), [rateRule, quantity, fat, snf]);
  const isFlatRate = rateRule?.calculation_method === 'flat_rate';

  const save = async (payload, farmer, overwrite) => {
    if (submittingRef.current) return;
    submittingRef.current = true;
    setIsSubmitting(true);
    if (overwrite) setDuplicateError('');
    try {
      const res = await api.recordCollection(payload, overwrite, overwrite);
      setFormSuccess({
        farmerName: res?.farmer_name || farmer?.full_name,
        farmerUid: res?.farmer_uid || farmer?.farmer_uid,
        date: res?.collection_date ?? payload.collection_date,
        session: res?.session ?? payload.session,
        quantity: res?.quantity_litres ?? payload.quantity_litres,
        rate: Number(res?.rate_per_litre ?? 0),
        amount: Number(res?.total_amount ?? 0),
      });
      // Clear quantity and notes, keeping date and session for fast consecutive entries
      setQuantity('');
      setNotes('');
      setDuplicate(null);
      if (onSaved) onSaved(res);
    } catch (err) {
      const message = err?.message || 'Failed to record milk collection.';
      if (overwrite) {
        setDuplicateError(message); // shown inside the open dialog
      } else if (isDuplicateConflict(err)) {
        setDuplicateError('');
        setDuplicate({ payload, farmer });
      } else {
        setFormError(message);
      }
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  };

  const handleSubmitCollection = async (e) => {
    if (e) e.preventDefault();
    if (submittingRef.current) return;
    setFormError('');
    setFormSuccess(null);

    if (!selectedFarmer) {
      setFormError('Select an active farmer.');
      return;
    }
    const problem = collectionDateError(collectionDate, today)
      || readingsError({ quantity, fat, snf, requireFatSnf: !isFlatRate });
    if (problem) {
      setFormError(problem);
      return;
    }
    const confirmText = backdateConfirmMessage(collectionDate, today);
    if (confirmText && !window.confirm(confirmText)) return;

    const payload = {
      farmer_id: Number(selectedFarmer.id),
      collection_date: collectionDate,
      session,
      quantity_litres: parseOptionalNumber(quantity),
      fat_percentage: parseOptionalNumber(fat),
      snf_percentage: parseOptionalNumber(snf),
      notes: notes.trim() || undefined,
    };
    await save(payload, selectedFarmer, false);
  };

  const confirmOverwrite = () => {
    if (duplicate) save(duplicate.payload, duplicate.farmer, true);
  };

  const closeDuplicate = () => {
    if (submittingRef.current) return;
    setDuplicate(null);
    setDuplicateError('');
  };

  return {
    today, dateBounds: entryDateBounds(today),
    farmerSearch, setFarmerSearch,
    activeFarmers, filteredFarmers, selectedFarmerId, setSelectedFarmerId: setChosenFarmerId, selectedFarmer,
    hiddenInactiveCount: farmers.length - activeFarmers.length,
    collectionDate, setCollectionDate, session, setSession,
    quantity, setQuantity, fat, setFat, snf, setSnf, notes, setNotes,
    rateRule, rateStatus, rateError, reloadRate, isFlatRate,
    previewRate: preview.rate, previewAmount: preview.amount,
    isSubmitting, formError, setFormError, formSuccess,
    duplicate, duplicateError, confirmOverwrite, closeDuplicate,
    handleSubmitCollection,
  };
}
