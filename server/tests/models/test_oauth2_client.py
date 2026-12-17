import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select

from polar.config import settings
from polar.kit.crypto import get_token_hash
from polar.kit.encryption import EncryptedString
from polar.models import OAuth2Client, User
from polar.oauth2.constants import CLI_CLIENT_IDS
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


def _build(user: User) -> OAuth2Client:
    client = OAuth2Client(
        client_id="polar_ci_test",
        user=user,
    )
    client.id = OAuth2Client.generate_id()
    return client


class TestHashSecret:
    def test_hashes_with_secret(self) -> None:
        assert OAuth2Client.hash_secret("polar_cs_test") == get_token_hash(
            "polar_cs_test"
        )

    def test_is_deterministic(self) -> None:
        assert OAuth2Client.hash_secret("polar_cs_test") == OAuth2Client.hash_secret(
            "polar_cs_test"
        )

    def test_none_returns_none(self) -> None:
        assert OAuth2Client.hash_secret(None) is None


class TestGetAllowedScope:
    def test_filters_by_registered_scope(self, user: User) -> None:
        client = _build(user)
        client.set_client_metadata({"scope": "openid user:read"})

        assert (
            client.get_allowed_scope("user:read identity_tokens:write") == "user:read"
        )

    @pytest.mark.parametrize("client_id", list(CLI_CLIENT_IDS.values()))
    def test_cli_client_gets_identity_tokens_scope(
        self, user: User, client_id: str
    ) -> None:
        client = _build(user)
        client.client_id = client_id
        client.set_client_metadata({"scope": "openid user:read"})

        assert (
            client.get_allowed_scope("user:read identity_tokens:write")
            == "user:read identity_tokens:write"
        )


class TestCheckClientSecret:
    def test_accepts_the_stored_secret(self, user: User) -> None:
        client = _build(user)
        client.client_secret_hash = OAuth2Client.hash_secret("cs-test")

        assert client.check_client_secret("cs-test")

    def test_rejects_another_secret(self, user: User) -> None:
        client = _build(user)
        client.client_secret_hash = OAuth2Client.hash_secret("cs-test")

        assert not client.check_client_secret("cs-other")

    def test_rejects_a_client_with_no_hash(self, user: User) -> None:
        client = _build(user)

        assert not client.check_client_secret("cs-test")

    def test_accepts_a_hash_from_a_retired_secret(
        self, user: User, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            settings, "HASH_SECRETS", {"k1": "retired", "k2": "current"}
        )
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k1")
        client = _build(user)
        client.client_secret_hash = OAuth2Client.hash_secret("cs-test")

        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k2")

        assert client.check_client_secret("cs-test")


@pytest.mark.anyio
class TestEncryptClassmethods:
    async def test_encrypt_client_secret(self, user: User) -> None:
        client = _build(user)

        encrypted = await OAuth2Client.encrypt_client_secret(client.id, "cs-test")

        assert isinstance(encrypted, EncryptedString)
        assert await encrypted.decrypt(id=str(client.id)) == "cs-test"

    async def test_encrypt_registration_access_token(self, user: User) -> None:
        client = _build(user)

        encrypted = await OAuth2Client.encrypt_registration_access_token(
            client.id, "crt-test"
        )

        assert isinstance(encrypted, EncryptedString)
        assert await encrypted.decrypt(id=str(client.id)) == "crt-test"

    async def test_encrypt_none_returns_none(self) -> None:
        row_id = OAuth2Client.generate_id()
        assert await OAuth2Client.encrypt_client_secret(row_id, None) is None
        assert (
            await OAuth2Client.encrypt_registration_access_token(row_id, None) is None
        )

    async def test_binds_ciphertext_to_row_id(self, user: User) -> None:
        client = _build(user)

        encrypted = await OAuth2Client.encrypt_client_secret(client.id, "cs-test")

        assert isinstance(encrypted, EncryptedString)
        with pytest.raises(InvalidTag):
            await encrypted.decrypt(id="not-the-row-id")

    async def test_encrypt_sync_variants_roundtrip(self, user: User) -> None:
        client = _build(user)

        client_secret = OAuth2Client.encrypt_client_secret_sync(client.id, "cs-test")
        registration_access_token = OAuth2Client.encrypt_registration_access_token_sync(
            client.id, "crt-test"
        )

        assert isinstance(client_secret, EncryptedString)
        assert isinstance(registration_access_token, EncryptedString)
        assert await client_secret.decrypt(id=str(client.id)) == "cs-test"
        assert await registration_access_token.decrypt(id=str(client.id)) == "crt-test"

    def test_encrypt_sync_none_returns_none(self) -> None:
        row_id = OAuth2Client.generate_id()
        assert OAuth2Client.encrypt_client_secret_sync(row_id, None) is None
        assert OAuth2Client.encrypt_registration_access_token_sync(row_id, None) is None


@pytest.mark.anyio
class TestSetters:
    async def test_set_client_secret_writes_all_copies(self, user: User) -> None:
        client = _build(user)

        await client.set_client_secret("cs-new")

        assert client.client_secret_hash == OAuth2Client.hash_secret("cs-new")
        assert isinstance(client.client_secret_encrypted, EncryptedString)
        assert (
            await client.client_secret_encrypted.decrypt(id=str(client.id)) == "cs-new"
        )

    async def test_set_registration_access_token_writes_all_copies(
        self, user: User
    ) -> None:
        client = _build(user)

        await client.set_registration_access_token("crt-new")

        assert client.registration_access_token_hash == OAuth2Client.hash_secret(
            "crt-new"
        )
        assert isinstance(client.registration_access_token_encrypted, EncryptedString)
        assert (
            await client.registration_access_token_encrypted.decrypt(id=str(client.id))
            == "crt-new"
        )


@pytest.mark.anyio
class TestReveal:
    async def test_get_client_secret_sync(self, user: User) -> None:
        client = _build(user)
        await client.set_client_secret("cs-test")

        assert client.get_client_secret_sync() == "cs-test"

    async def test_get_registration_access_token_sync(self, user: User) -> None:
        client = _build(user)
        await client.set_registration_access_token("crt-test")

        assert client.get_registration_access_token_sync() == "crt-test"

    def test_returns_none_without_a_ciphertext(self, user: User) -> None:
        client = _build(user)

        assert client.get_client_secret_sync() is None
        assert client.get_registration_access_token_sync() is None


@pytest.mark.anyio
class TestPersistence:
    async def test_round_trip_through_database(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        user: User,
    ) -> None:
        client = _build(user)
        await client.set_client_secret("cs-test")
        await client.set_registration_access_token("crt-test")
        await save_fixture(client)
        client_id = client.id

        session.expunge_all()
        loaded = await session.scalar(
            select(OAuth2Client).where(OAuth2Client.id == client_id)
        )

        assert loaded is not None
        assert loaded.client_secret_hash == OAuth2Client.hash_secret("cs-test")
        assert isinstance(loaded.client_secret_encrypted, EncryptedString)
        assert await loaded.client_secret_encrypted.decrypt(id=str(loaded.id)) == (
            "cs-test"
        )
        assert loaded.registration_access_token_hash == OAuth2Client.hash_secret(
            "crt-test"
        )
        assert isinstance(loaded.registration_access_token_encrypted, EncryptedString)
        assert await loaded.registration_access_token_encrypted.decrypt(
            id=str(loaded.id)
        ) == ("crt-test")
