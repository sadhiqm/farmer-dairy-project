// Client-side rate preview calculation (server remains authoritative; mirrors compute_rate in
// backend/app/routers/rates.py). Numeric rule fields use `??`, never `||`, so a configured 0
// (e.g. a zero SNF step or a minimum rate of 0) is respected.
export function computePreviewRate(activeRateRule, f, s) {
  let rate = 40.0;
  if (activeRateRule.calculation_method === 'flat_rate') {
    rate = activeRateRule.flat_rate ?? activeRateRule.base_rate ?? 40.0;
  } else {
    const fat = f ?? activeRateRule.base_fat;
    const snf = s ?? activeRateRule.base_snf;
    const fatDiff = fat - activeRateRule.base_fat;
    const snfDiff = snf - activeRateRule.base_snf;
    const calculatedRate = activeRateRule.base_rate +
      (fatDiff * 10 * activeRateRule.fat_rate_step) +
      (snfDiff * 10 * activeRateRule.snf_rate_step);
    const minR = activeRateRule.min_rate ?? 20.0;
    const maxR = activeRateRule.max_rate ?? 80.0;
    rate = Math.max(minR, Math.min(calculatedRate, maxR));
  }

  return Math.round(rate * 100) / 100;
}

// Form text -> number, or null when empty/invalid (null = "use the rule's base value", as on the server).
export function parseOptionalNumber(value) {
  if (value === null || value === undefined || String(value).trim() === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

// Live preview for the entry form: rate per litre and amount, or null when there is no rule.
export function previewFor(rule, quantity, fat, snf) {
  if (!rule) return { rate: null, amount: null };
  const rate = computePreviewRate(rule, parseOptionalNumber(fat), parseOptionalNumber(snf));
  const q = parseOptionalNumber(quantity) || 0;
  return { rate, amount: Math.round(q * rate * 100) / 100 };
}
