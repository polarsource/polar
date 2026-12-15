import hmac

from reauth.tokens import ChecksummedTokenProvider, HMACTokenVerifier

from polar.kit.crypto import get_token_hash, get_token_hash_candidates
from polar.kit.hash_secrets import LEGACY_STAGE, get_hash_secrets


def get_verifier(purpose: str) -> HMACTokenVerifier:
    secrets = get_hash_secrets()
    keys = {LEGACY_STAGE: secrets.legacy, **secrets.secrets}
    current_id = secrets.current_id or LEGACY_STAGE
    derived = {
        key_id: hmac.digest(key.encode(), f"reauth:{purpose}".encode(), "sha256")
        for key_id, key in keys.items()
    }
    if purpose == "backup_codes":
        # Previously issued codes can be relabeled, but cannot be rehashed offline.
        legacy = {
            f"raw-{key_id}": key.encode()
            for key_id, key in keys.items()
            if len(key.encode()) >= 32
        }
        if legacy.keys() & derived.keys():
            raise ValueError("Conflicting backup code key IDs")
        derived.update(legacy)
    return HMACTokenVerifier(current_key_id=current_id, keys=derived)


def get_token_provider(prefix: str) -> ChecksummedTokenProvider:
    return ChecksummedTokenProvider(prefix=prefix, verifier=get_verifier(prefix))


class BackupCodeVerifier:
    def __init__(self) -> None:
        self.verifier = get_verifier("backup_codes")

    async def create(self, secret: str) -> str:
        # Keep new enrollments readable until all 0.5 workers have drained.
        return get_token_hash(secret)

    async def verify_and_update(
        self, secret: str, verifier: str
    ) -> tuple[bool, str | None]:
        if verifier.count("$") > 1:
            return await self.verifier.verify_and_update(secret, verifier)

        if not secret.isascii():
            return False, None
        candidates = get_token_hash_candidates(secret)
        if not any(
            hmac.compare_digest(verifier, value) for value in candidates.values()
        ):
            return False, None
        return True, await self.create(secret)
