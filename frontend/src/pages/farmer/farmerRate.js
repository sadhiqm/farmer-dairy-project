// Headline "rate today" for a rate rule: a flat-rate rule pays `flat_rate` per litre (falling back to
// base_rate, like the server); a fat/SNF rule pays `base_rate` at the standard fat/SNF.
// Returns null when there is no rule or no usable number.
export function ruleRatePerLitre(rule) {
  if (!rule) return null;
  const value = rule.calculation_method === 'flat_rate' ? (rule.flat_rate ?? rule.base_rate) : rule.base_rate;
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}
