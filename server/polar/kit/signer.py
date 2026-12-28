"""Signing for the JWS the platform issues: OAuth2 id_tokens and the SSO client
assertion.

A signer names the key it signs with and produces the signature over an
assembled JWS signing input. :class:`KMSSigner` calls KMS, so the private key
never enters the process; :class:`LocalSigner` signs in process from the
configured key set, so local development and CI need no cloud access.

See ADR-0010:
``adr/0010-jwks-signing-keys-in-kms.md``.
"""

import base64
import contextlib
import contextvars
import functools
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Final, Protocol

import boto3
from botocore.config import Config
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from joserfc.jwk import ECKey, KeySet, RSAKey
from jwt import PyJWK

from polar.config import settings
from polar.kit.jwk import load_jwks

RS256: Final = "RS256"
ES256: Final = "ES256"


class Signer(Protocol):
    """Signs a JWS and publishes the public half of the key it used.

    ``kid``, ``algorithm`` and ``sign`` are also reauth's ``Signer`` protocol,
    so the same instance authenticates the SSO client. They are plain
    attributes there, so keep them assigned rather than computed.
    """

    kid: str
    algorithm: str

    def sign(self, signing_input: bytes) -> bytes: ...

    def public_jwk(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class SigningKeys:
    current: Signer
    published: tuple[Signer, ...]
    verification_keys: dict[str, PyJWK]
    signers_by_algorithm: dict[str, Signer]


_signing_keys = contextvars.ContextVar[SigningKeys | None]("signing_keys", default=None)


@contextlib.contextmanager
def signing_keys_context(keys: SigningKeys) -> Iterator[None]:
    token = _signing_keys.set(keys)
    try:
        yield
    finally:
        _signing_keys.reset(token)


class KMSSigner:
    def __init__(self, key_id: str) -> None:
        # The key id alone: the ARN would carry the account id into a public
        # document.
        self.kid = key_id.rsplit("/", 1)[-1]
        self._key_id = key_id
        self._public_key = self._load_public_jwk()
        self.algorithm: str = self._public_key["alg"]

    @functools.cached_property
    def _client(self) -> Any:
        return boto3.client(
            "kms",
            region_name=settings.AWS_REGION,
            config=Config(
                connect_timeout=3,
                read_timeout=5,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    def _load_public_jwk(self) -> dict[str, Any]:
        public_key = serialization.load_der_public_key(
            self._client.get_public_key(KeyId=self._key_id)["PublicKey"]
        )
        if isinstance(public_key, rsa.RSAPublicKey):
            return RSAKey.import_key(
                public_key, {"kid": self.kid, "use": "sig", "alg": RS256}
            ).as_dict()
        if isinstance(public_key, ec.EllipticCurvePublicKey) and isinstance(
            public_key.curve, ec.SECP256R1
        ):
            return ECKey.import_key(
                public_key, {"kid": self.kid, "use": "sig", "alg": ES256}
            ).as_dict()
        raise ValueError(f"Unsupported signing key: {self.kid}")

    def sign(self, signing_input: bytes) -> bytes:
        is_ecdsa = self.algorithm == ES256
        response = self._client.sign(
            KeyId=self._key_id,
            Message=signing_input,
            MessageType="RAW",
            SigningAlgorithm=(
                "ECDSA_SHA_256" if is_ecdsa else "RSASSA_PKCS1_V1_5_SHA_256"
            ),
        )
        signature: bytes = response["Signature"]
        if is_ecdsa:
            # KMS returns DER, while JOSE requires fixed-width r and s.
            r, s = decode_dss_signature(signature)
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return signature

    def public_jwk(self) -> dict[str, Any]:
        return self._public_key


class LocalSigner:
    """Signs in process with a key from the configured set."""

    def __init__(self, jwks: KeySet, kid: str) -> None:
        self.algorithm = RS256
        self.kid = kid
        self._key = jwks.get_by_kid(kid)
        private_key = self._key.private_key
        assert isinstance(private_key, rsa.RSAPrivateKey)
        self._private_key = private_key

    def sign(self, signing_input: bytes) -> bytes:
        return self._private_key.sign(
            signing_input, padding.PKCS1v15(), hashes.SHA256()
        )

    def public_jwk(self) -> dict[str, Any]:
        return self._key.as_dict(private=False)


@functools.cache
def _kms_signer(key_id: str) -> KMSSigner:
    return KMSSigner(key_id)


@functools.cache
def _local_signer(kid: str) -> LocalSigner:
    return LocalSigner(load_jwks(settings.LOCAL_JWKS), kid)


def _get_configured_signer() -> Signer:
    if settings.is_production() or settings.is_sandbox():
        key_id = settings.AWS_JWKS_KMS_KEY_ID
        if key_id is None:
            raise RuntimeError(
                "POLAR_AWS_JWKS_KMS_KEY_ID is required in this environment"
            )
        return _kms_signer(key_id)
    return _local_signer(settings.LOCAL_JWK_KID)


def _get_configured_signers(current: Signer) -> Iterator[Signer]:
    yield current
    for key_id in settings.AWS_JWKS_KMS_PUBLISHED_KEY_IDS:
        if key_id.rsplit("/", 1)[-1] != current.kid:
            yield _kms_signer(key_id)


def _signers_by_algorithm(
    current: Signer, published: Iterable[Signer]
) -> dict[str, Signer]:
    published_by_kid = {signer.kid: signer for signer in published}
    signers: dict[str, Signer] = {}
    # Terraform sends signing-enabled generations newest first.
    for key_id in settings.AWS_JWKS_KMS_SIGNING_KEY_IDS:
        if signer := published_by_kid.get(key_id.rsplit("/", 1)[-1]):
            signers.setdefault(signer.algorithm, signer)
    signers.setdefault(current.algorithm, current)
    return signers


def load_signing_keys() -> SigningKeys:
    current = _get_configured_signer()
    published = tuple(_get_configured_signers(current))
    signers_by_algorithm = _signers_by_algorithm(current, published)
    if RS256 not in signers_by_algorithm:
        raise RuntimeError("An RS256 signing key is required for OIDC ID tokens")
    return SigningKeys(
        current=current,
        published=published,
        verification_keys={
            signer.kid: PyJWK(signer.public_jwk(), algorithm=signer.algorithm)
            for signer in published
        },
        signers_by_algorithm=signers_by_algorithm,
    )


def get_signer() -> Signer:
    keys = _signing_keys.get()
    return keys.current if keys is not None else _get_configured_signer()


def get_signers_by_algorithm() -> dict[str, Signer]:
    keys = _signing_keys.get()
    if keys is not None:
        return keys.signers_by_algorithm
    current = _get_configured_signer()
    return _signers_by_algorithm(current, _get_configured_signers(current))


def get_published_signers() -> Iterator[Signer]:
    keys = _signing_keys.get()
    if keys is not None:
        yield from keys.published
    else:
        yield from _get_configured_signers(_get_configured_signer())


def get_verification_key(kid: str) -> PyJWK | None:
    keys = _signing_keys.get()
    if keys is not None:
        return keys.verification_keys.get(kid)
    for signer in get_published_signers():
        if signer.kid == kid:
            return PyJWK(signer.public_jwk(), algorithm=signer.algorithm)
    return None


def _b64url(value: bytes) -> bytes:
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def sign_jws(claims: dict[str, Any], signer: Signer) -> str:
    """Assembles a compact JWS and signs it."""
    header = {"typ": "JWT", "alg": signer.algorithm, "kid": signer.kid}
    signing_input = b".".join(
        (
            _b64url(json.dumps(header, separators=(",", ":")).encode()),
            _b64url(json.dumps(claims, separators=(",", ":")).encode()),
        )
    )
    return b".".join((signing_input, _b64url(signer.sign(signing_input)))).decode()
