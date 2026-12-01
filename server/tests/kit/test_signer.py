import jwt as pyjwt
import pytest
from authlib.jose import JsonWebKey
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from pytest_mock import MockerFixture

from polar.config import Environment, settings
from polar.kit import jwt, signer
from polar.kit.signer import KMSSigner


def test_local_signature_verifies_against_the_published_key() -> None:
    local = signer.get_signer()
    signing_input = b"header.claims"

    signature = local.sign(signing_input)

    published = JsonWebKey.import_key(local.public_jwk())
    published.get_public_key().verify(
        signature, signing_input, padding.PKCS1v15(), hashes.SHA256()
    )


def test_local_signer_publishes_only_the_public_key() -> None:
    local = signer.get_signer()

    published = local.public_jwk()

    assert published["kid"] == settings.LOCAL_JWK_KID
    assert {"kty", "n", "e"}.issubset(published)
    assert not {"d", "p", "q", "dp", "dq", "qi", "oth"} & set(published)


@pytest.fixture
def kms_rsa_public_key(mocker: MockerFixture) -> None:
    public_key = JsonWebKey.import_key(
        signer.get_signer().public_jwk()
    ).get_public_key()
    kms = mocker.patch("polar.kit.signer.boto3.client").return_value
    kms.get_public_key.return_value = {
        "PublicKey": public_key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    }


@pytest.mark.usefixtures("kms_rsa_public_key")
def test_kms_kid_is_the_key_id_not_the_arn() -> None:
    kms = KMSSigner("arn:aws:kms:us-east-2:123456789012:key/2f5a7b1c")

    assert kms.kid == "2f5a7b1c"


@pytest.mark.usefixtures("kms_rsa_public_key")
def test_published_signers_lead_with_the_current_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = "arn:aws:kms:us-east-2:123456789012:key/aaaa1111"
    retired = "arn:aws:kms:us-east-2:123456789012:key/bbbb2222"
    monkeypatch.setattr(settings, "ENV", Environment.production)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", current)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_PUBLISHED_KEY_IDS", [retired, current])

    published = signer.get_published_signers()

    assert [s.kid for s in published] == ["aaaa1111", "bbbb2222"]


@pytest.mark.usefixtures("kms_rsa_public_key")
def test_published_signers_include_the_current_key_the_list_omits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = "arn:aws:kms:us-east-2:123456789012:key/cccc3333"
    other = "arn:aws:kms:us-east-2:123456789012:key/dddd4444"
    monkeypatch.setattr(settings, "ENV", Environment.production)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", current)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_PUBLISHED_KEY_IDS", [other])

    published = signer.get_published_signers()

    assert [s.kid for s in published] == ["cccc3333", "dddd4444"]


def test_get_signer_requires_the_kms_key_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", Environment.production)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", None)

    with pytest.raises(RuntimeError, match="POLAR_AWS_JWKS_KMS_KEY_ID"):
        signer.get_signer()


@pytest.mark.usefixtures("kms_rsa_public_key")
def test_get_signer_follows_a_moved_current_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", Environment.production)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", "2f5a7b1c")
    assert signer.get_signer().kid == "2f5a7b1c"

    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", "8d3e9a4f")
    assert signer.get_signer().kid == "8d3e9a4f"


def test_kms_rotation_preserves_rsa_tokens_after_switching_to_es256(
    monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
) -> None:
    rsa_id = "rsa-generation"
    rsa3072_id = "rsa3072-generation"
    ec_id = "ec-generation"
    rsa_keys = {
        rsa_id: rsa.generate_private_key(public_exponent=65537, key_size=2048),
        rsa3072_id: rsa.generate_private_key(public_exponent=65537, key_size=3072),
    }
    ec_key = ec.generate_private_key(ec.SECP256R1())

    def get_public_key(*, KeyId: str) -> dict[str, bytes]:
        public_keys: dict[str, rsa.RSAPublicKey | ec.EllipticCurvePublicKey] = {
            **{kid: key.public_key() for kid, key in rsa_keys.items()},
            ec_id: ec_key.public_key(),
        }
        public_key = public_keys[KeyId]
        return {
            "PublicKey": public_key.public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        }

    def sign(
        *, KeyId: str, Message: bytes, MessageType: str, SigningAlgorithm: str
    ) -> dict[str, bytes]:
        assert MessageType == "RAW"
        if KeyId in rsa_keys:
            assert SigningAlgorithm == "RSASSA_PKCS1_V1_5_SHA_256"
            return {
                "Signature": rsa_keys[KeyId].sign(
                    Message, padding.PKCS1v15(), hashes.SHA256()
                )
            }
        assert KeyId == ec_id
        assert SigningAlgorithm == "ECDSA_SHA_256"
        return {"Signature": ec_key.sign(Message, ec.ECDSA(hashes.SHA256()))}

    kms = mocker.patch("polar.kit.signer.boto3.client").return_value
    kms.get_public_key.side_effect = get_public_key
    kms.sign.side_effect = sign
    monkeypatch.setattr(settings, "ENV", Environment.production)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", rsa_id)
    monkeypatch.setattr(settings, "AWS_JWKS_KMS_PUBLISHED_KEY_IDS", [rsa_id, ec_id])

    rsa_token = jwt.encode_sync(data={}, type="discord_oauth")
    keys = [key.public_jwk() for key in signer.get_published_signers()]
    assert [(key["kid"], key["kty"], key["alg"]) for key in keys] == [
        (rsa_id, "RSA", "RS256"),
        (ec_id, "EC", "ES256"),
    ]
    assert keys[1]["crv"] == "P-256"
    assert "d" not in keys[1]
    assert set(signer.load_signing_keys().signers_by_algorithm) == {"RS256"}

    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", ec_id)
    with pytest.raises(RuntimeError, match="An RS256 signing key is required"):
        signer.load_signing_keys()

    monkeypatch.setattr(settings, "AWS_JWKS_KMS_SIGNING_KEY_IDS", [rsa_id, ec_id])
    signing_keys = signer.load_signing_keys()
    assert signing_keys.signers_by_algorithm["RS256"].kid == rsa_id
    assert signing_keys.signers_by_algorithm["ES256"].kid == ec_id
    ec_token = jwt.encode_sync(data={}, type="discord_oauth")
    assert pyjwt.get_unverified_header(ec_token) == {
        "typ": "JWT",
        "alg": "ES256",
        "kid": ec_id,
    }

    for token in (rsa_token, ec_token):
        assert (
            jwt.decode_sync(token=token, type="discord_oauth")["type"]
            == "discord_oauth"
        )

    monkeypatch.setattr(settings, "AWS_JWKS_KMS_KEY_ID", rsa_id)
    monkeypatch.setattr(
        settings, "AWS_JWKS_KMS_PUBLISHED_KEY_IDS", [rsa_id, ec_id, rsa3072_id]
    )
    monkeypatch.setattr(
        settings, "AWS_JWKS_KMS_SIGNING_KEY_IDS", [rsa3072_id, rsa_id, ec_id]
    )
    signing_keys = signer.load_signing_keys()
    assert signing_keys.current.kid == rsa_id
    with signer.signing_keys_context(signing_keys):
        id_token = signer.sign_jws(
            {"sub": "client"}, signer.get_signers_by_algorithm()["RS256"]
        )
        assert pyjwt.get_unverified_header(id_token)["kid"] == rsa3072_id
        assert pyjwt.decode(
            id_token,
            signing_keys.verification_keys[rsa3072_id].key,
            algorithms=["RS256"],
        ) == {"sub": "client"}
        assert (
            jwt.decode_sync(token=rsa_token, type="discord_oauth")["type"]
            == "discord_oauth"
        )

    monkeypatch.setattr(settings, "AWS_JWKS_KMS_SIGNING_KEY_IDS", [ec_id, rsa_id])
    signing_keys = signer.load_signing_keys()
    assert signing_keys.signers_by_algorithm["RS256"].kid == rsa_id
    assert rsa3072_id in signing_keys.verification_keys
