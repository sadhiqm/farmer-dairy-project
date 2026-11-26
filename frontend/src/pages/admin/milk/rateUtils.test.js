import { describe, it, expect } from 'vitest';
import { computePreviewRate, parseOptionalNumber, previewFor } from './rateUtils';

const formula = {
  calculation_method: 'fat_snf_formula', base_rate: 41, base_fat: 4, base_snf: 8.5,
  fat_rate_step: 0.45, snf_rate_step: 0.3, min_rate: 20, max_rate: 80, flat_rate: 40,
};

describe('computePreviewRate', () => {
  it('applies the fat/SNF formula', () => {
    expect(computePreviewRate(formula, 4.4, 8.7)).toBeCloseTo(43.4, 2);
  });
  it('clamps to the rule bounds', () => {
    expect(computePreviewRate(formula, 20, 20)).toBe(80);
    expect(computePreviewRate(formula, 0, 0)).toBe(20);
  });
  it('uses the flat rate for flat_rate rules and falls back to base_rate', () => {
    expect(computePreviewRate({ ...formula, calculation_method: 'flat_rate' }, 9, 9)).toBe(40);
    expect(computePreviewRate({ ...formula, calculation_method: 'flat_rate', flat_rate: undefined }, 9, 9)).toBe(41);
  });
  it('respects a configured 0 (no silent fallback to defaults)', () => {
    // min_rate 0 must not become 20: a very low quality sample can price below 20.
    expect(computePreviewRate(formula, 0.5, 6)).toBe(20);
    expect(computePreviewRate({ ...formula, min_rate: 0 }, 0.5, 6)).toBeCloseTo(17.75, 2);
    // max_rate 0 clamps everything to 0 rather than to the default 80.
    expect(computePreviewRate({ ...formula, min_rate: 0, max_rate: 0 }, 5, 9)).toBe(0);
    // flat rate 0 is a real configuration.
    expect(computePreviewRate({ ...formula, calculation_method: 'flat_rate', flat_rate: 0 }, 4, 8.5)).toBe(0);
  });
  it('uses the rule base fat/SNF when a reading is missing (like the server)', () => {
    expect(computePreviewRate(formula, null, null)).toBe(41);
  });
});

describe('entry form preview', () => {
  it('parses optional numbers', () => {
    expect(parseOptionalNumber('')).toBeNull();
    expect(parseOptionalNumber('  ')).toBeNull();
    expect(parseOptionalNumber('abc')).toBeNull();
    expect(parseOptionalNumber('0')).toBe(0);
    expect(parseOptionalNumber('12.25')).toBe(12.25);
  });
  it('computes rate and amount for two-decimal quantities, nothing without a rule', () => {
    expect(previewFor(formula, '12.25', '4', '8.5')).toEqual({ rate: 41, amount: 502.25 });
    expect(previewFor(null, '12', '4', '8.5')).toEqual({ rate: null, amount: null });
    expect(previewFor(formula, '', '4', '8.5')).toEqual({ rate: 41, amount: 0 });
  });
});
