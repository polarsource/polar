# ADR-0017: Cryptography baseline

**Status**: Accepted

**Area**: Cross-cutting

**Date**: 2026-12-14

## Context

With new developments in cryptography and vague rumours and recommendations we
need up to date guidelines for the crypto we use, so here it is.

## Decision

Use a post-quantum algorithm wherever practically possible. Where it's not, use the
fallback in the table. Give every key an ID so we can swap it later.

| Use | Preferred | Fallback |
|---|---|---|
| Key exchange (TLS, VPN) | TLS 1.3 with an RFC 10024 hybrid group (`X25519MLKEM768`, `SecP384r1MLKEM1024`) | TLS 1.3 with ECDHE |
| Encrypting to a public key | ML-KEM | ECDH on P-384 with AES-256-GCM |
| Signatures | ML-DSA | ECDSA on P-384; RSA-3072 where a specification requires RSA |
| Symmetric encryption | AES-256-GCM | |
| Hashes and HMACs | SHA-384 or SHA-512 | SHA-256 where a specification or counterparty requires it |

- **Keys we create** follow the table. New keys on P-256, X25519, Ed25519 or RSA below 3072
  bits are a violation of this ADR.
- **Settings a provider exposes** take the post-quantum option when one exists: a TLS security
  policy, a certificate key algorithm, a minimum protocol version etc.
- **For clients that negotiate key exchange for us** (Tailscale, OpenSSL in our images) we use a
  version that offers the hybrid group.
- **Keys a counterparty dictates** (GitHub App keys, Sign in with Apple, a merchant's identity
  provider, DKIM as our email provider issues it etc) are exempt. Clearly document each such usage
  with why it's needed.

## Alternatives considered

- **CNSA 2.0 in full** (ML-KEM-1024, ML-DSA-87, SHA-384): our providers, JOSE libraries and
  merchants' verifiers do not support it end to end.
- **Hash-based signatures (SLH-DSA) or FrodoKEM**: the most conservative assumptions, but
  signatures start at 8 KB and no provider we depend on offers either. :disappointed:

## References

- [ADR-0008: Encrypt secrets at rest](0008-encrypt-secrets-at-rest.md) and
  [ADR-0010: JWKS signing keys live in KMS and rotate by kid](0010-jwks-signing-keys-in-kms.md).
- [NSA advises immediate transition to post-quantum cryptography](https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/),
  and the referenced security advisory [NSA CSA: Immediate Actions to Push Toward Post-Quantum](https://media.defense.gov/2026/Dec/01/2004039413/-1/-1/0/CSA_Immediate_Actions_Push_Toward_PQC.PDF).
- NIST [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) (ML-KEM),
  [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) (ML-DSA) and
  [IR 8547](https://csrc.nist.gov/pubs/ir/8547/final) (transition timeline).
- [RFC 10024](https://www.rfc-editor.org/info/rfc10024) (hybrid key agreement for TLS 1.3) and
  [RFC 9964](https://www.rfc-editor.org/info/rfc9964/) (ML-DSA for JOSE and COSE).
- [Tailscale: Post-quantum cryptography](https://tailscale.com/docs/concepts/post-quantum-cryptography).
- [Google Security: Keeping HTTPS Connections Safe in Chrome](https://blog.google/security/keeping-https-connections-safe-in-chrome/).
