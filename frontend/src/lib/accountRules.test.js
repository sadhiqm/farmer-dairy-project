import { describe, it, expect } from 'vitest';
import {
  normalizeMobile, mobileError, pinError, ifscError, bankAccountError, postalPinError,
  usernameError, emailError, passwordError, generatePin, generatePassword, firstError,
} from './accountRules';

describe('account rules (mirror of the server checks)', () => {
  it('normalises Indian mobile numbers in any common format', () => {
    expect(normalizeMobile('98450 12345')).toBe('9845012345');
    expect(normalizeMobile('+91 98450-12345')).toBe('9845012345');
    expect(normalizeMobile('09845012345')).toBe('9845012345');
    expect(normalizeMobile('5845012345')).toBeNull();
    expect(normalizeMobile('12345')).toBeNull();
    expect(mobileError('9845012345')).toBe('');
    expect(mobileError('')).not.toBe('');
  });

  it('rejects malformed and guessable PINs', () => {
    expect(pinError('12')).toMatch(/4 digits/);
    expect(pinError('1111')).toMatch(/guessable/);
    expect(pinError('1234')).toMatch(/guessable/);
    expect(pinError('5826')).toBe('');
  });

  it('checks optional bank and address fields only when filled', () => {
    expect(ifscError('')).toBe('');
    expect(ifscError('sbin0001234')).toBe('');
    expect(ifscError('SBIN123')).not.toBe('');
    expect(bankAccountError('1234 5678 9012')).toBe('');
    expect(bankAccountError('12AB')).not.toBe('');
    expect(postalPinError('577202')).toBe('');
    expect(postalPinError('12345')).not.toBe('');
  });

  it('checks staff usernames, emails and passwords', () => {
    expect(usernameError('ravi.k')).toBe('');
    expect(usernameError('ab')).not.toBe('');
    expect(usernameError('bad name')).not.toBe('');
    expect(emailError('ravi@example.com')).toBe('');
    expect(emailError('ravi')).not.toBe('');
    expect(passwordError('short1')).toMatch(/8 to 128/);
    expect(passwordError('allletters')).toMatch(/letter and a digit/);
    expect(passwordError('ravi2024x', 'Ravi')).toMatch(/username/);
    expect(passwordError('Milk2024ok', 'ravi')).toBe('');
  });

  it('generates PINs and passwords that pass the rules', () => {
    for (let i = 0; i < 200; i += 1) {
      expect(pinError(generatePin())).toBe('');
      expect(passwordError(generatePassword())).toBe('');
    }
  });

  it('firstError picks the first problem', () => {
    expect(firstError('', 'b', 'c')).toBe('b');
    expect(firstError('', '')).toBe('');
  });
});
