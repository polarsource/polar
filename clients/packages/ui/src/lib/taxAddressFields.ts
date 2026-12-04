import { FIXED_STATE_OPTIONS } from './states'

export type TaxAddressField = 'country' | 'state' | 'postal_code' | 'city'

// Mirrors server/polar/kit/address.py: these fields feed tax calculation, so
// the backend refuses to change them on an existing order.
const STATE_TAX_COUNTRIES = ['US', 'CA', 'BR', 'IN']
const POSTAL_CODE_TAX_COUNTRIES = ['US', 'ES', 'PT']
const CITY_TAX_COUNTRIES = ['BR']

export const getTaxAddressFields = (
  country?: string | null,
): TaxAddressField[] => {
  const fields: TaxAddressField[] = ['country']
  if (!country) {
    return fields
  }
  if (STATE_TAX_COUNTRIES.includes(country)) {
    fields.push('state')
  }
  if (POSTAL_CODE_TAX_COUNTRIES.includes(country)) {
    fields.push('postal_code')
  }
  if (CITY_TAX_COUNTRIES.includes(country)) {
    fields.push('city')
  }
  return fields
}

const isValidTaxField = (
  address: Partial<Record<TaxAddressField, string | null>>,
  field: TaxAddressField,
) => {
  const value = address[field]
  if (!value) {
    return false
  }
  const states = address.country
    ? FIXED_STATE_OPTIONS[address.country]
    : undefined
  if (field === 'state' && states) {
    return value in states
  }
  return true
}

// Mirrors Address.get_locked_tax_fields: a missing or invalid stored value
// can still be corrected.
export const getLockedTaxAddressFields = (
  address: Partial<Record<TaxAddressField, string | null>> & {
    country: string
  },
): TaxAddressField[] =>
  getTaxAddressFields(address.country).filter((field) =>
    isValidTaxField(address, field),
  )
