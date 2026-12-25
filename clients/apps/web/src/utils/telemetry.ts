// Agent claim link tokens are live secrets carried in the claim page URL, in
// return_to (URL-encoded) and in the claim summary API path (ADR-0013). Their
// characters are URL-safe, so encoding never hides the prefix.
const CLAIM_LINK_TOKEN = /polar_acl_[A-Za-z0-9]+/g

const isPlainObject = (value: object): value is Record<string, unknown> => {
  const prototype = Object.getPrototypeOf(value)
  return prototype === Object.prototype || prototype === null
}

const redactStrings = <T>(
  value: T,
  redact: (text: string) => string,
  ancestors = new WeakSet<object>(),
): T => {
  if (typeof value === 'string') {
    return redact(value) as T
  }
  if (value instanceof URL) {
    return new URL(redact(value.href)) as T
  }
  if (typeof value !== 'object' || value === null) {
    return value
  }
  if (ancestors.has(value)) {
    return '[Circular]' as T
  }
  if (!Array.isArray(value) && !isPlainObject(value)) {
    return value
  }
  ancestors.add(value)
  const redacted = Array.isArray(value)
    ? value.map((item) => redactStrings(item, redact, ancestors))
    : Object.fromEntries(
        Object.entries(value).map(([key, item]) => [
          redact(key),
          redactStrings(item, redact, ancestors),
        ]),
      )
  ancestors.delete(value)
  return redacted as T
}

export const redactClaimTokens = <T>(value: T): T =>
  redactStrings(value, (text) => text.replace(CLAIM_LINK_TOKEN, '{link_token}'))

// `email` and `customer_email` query values, also inside an encoded return_to.
const EMAIL_PARAM = /([?&](?:customer_)?email=)[^&#"'\s]+/gi
const ENCODED_EMAIL_PARAM =
  /(%(?:25)*(?:3F|26)(?:customer_)?email%(?:25)*3D)(?:(?!%(?:25)*(?:26|23))[^&#"'\s])+/gi

export const redactEmailParams = <T>(value: T): T =>
  redactStrings(value, (text) =>
    text
      .replace(EMAIL_PARAM, '$1{email}')
      .replace(ENCODED_EMAIL_PARAM, '$1{email}'),
  )

// Session tokens, checkout client secrets, one-time link tokens and Stripe
// intent secrets. Encoding never hides them, as their prefixes are URL-safe.
const SECRET_TOKEN =
  /(?:polar_(?:ac|cev|cst|c|ev|mst|oi|st)_|(?:pi|seti)_[A-Za-z0-9]+_secret_)[A-Za-z0-9]+/g

export const redactSecretTokens = <T>(value: T): T =>
  redactStrings(value, (text) => text.replace(SECRET_TOKEN, '{token}'))
