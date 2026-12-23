import type { StoredNumber } from './api'

export function plotNumber(value: StoredNumber | null): number | null {
  if (value === null) return null
  const [numerator, denominator = '1'] = String(value).split('/')
  const number = Number(numerator) / Number(denominator)
  return Number.isFinite(number) ? number : null
}

export function axisLabel(number: number) {
  return new Intl.NumberFormat(undefined, { notation: 'compact', maximumSignificantDigits: 4 }).format(number)
}
