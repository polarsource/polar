"""
License key load test scenarios.

The customer portal license key endpoints take no credentials, so apps call them
straight from every process that needs a license: one pod per tunnel, scaled
gateways, spot instances. These scenarios reproduce that traffic.

- LicenseKeySharedKeyUser: every user validates the same key, like many pods
  sharing one license. Shows contention on the license key row.
- LicenseKeyManyKeysUser: users validate random keys from the seeded set.
- LicenseKeyActivationUser: validates the seeded activation of the first key.
- LicenseKeyActivateDeactivateUser: activates then deactivates a device.

Seed data first with `uv run python -m load_tests.seed_license_keys`.
"""

import random

from locust import FastHttpUser, task

from load_tests.config import config

VALIDATE_PATH = "/v1/customer-portal/license-keys/validate"
ACTIVATE_PATH = "/v1/customer-portal/license-keys/activate"
DEACTIVATE_PATH = "/v1/customer-portal/license-keys/deactivate"


def _require_seed() -> tuple[str, list[str]]:
    if not config.organization_id or not config.license_keys:
        raise ValueError(
            "LOAD_TEST_ORGANIZATION_ID and LOAD_TEST_LICENSE_KEYS are required. "
            "Run `uv run python -m load_tests.seed_license_keys` to create them."
        )
    return config.organization_id, config.license_keys


class LicenseKeyUser(FastHttpUser):
    abstract = True

    organization_id: str
    license_keys: list[str]
    headers: dict[str, str]

    def on_start(self) -> None:
        self.organization_id, self.license_keys = _require_seed()
        self.headers = (
            {"Polar-Version": config.api_version} if config.api_version else {}
        )

    def validate(self, key: str, name: str, **extra: str) -> None:
        with self.client.post(
            VALIDATE_PATH,
            json={"key": key, "organization_id": self.organization_id, **extra},
            name=name,
            headers=self.headers,
            catch_response=True,
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"{response.status_code}: {response.text}")


class LicenseKeySharedKeyUser(LicenseKeyUser):
    @task
    def validate_shared_key(self) -> None:
        self.validate(self.license_keys[0], "[License Keys] Validate shared key")


class LicenseKeyManyKeysUser(LicenseKeyUser):
    @task
    def validate_random_key(self) -> None:
        self.validate(
            random.choice(self.license_keys), "[License Keys] Validate random key"
        )


class LicenseKeyActivationUser(LicenseKeyUser):
    def on_start(self) -> None:
        super().on_start()
        if not config.license_key_activation_id:
            raise ValueError("LOAD_TEST_LICENSE_KEY_ACTIVATION_ID is required.")

    @task
    def validate_activation(self) -> None:
        assert config.license_key_activation_id is not None
        self.validate(
            self.license_keys[0],
            "[License Keys] Validate with activation",
            activation_id=config.license_key_activation_id,
        )


class LicenseKeyActivateDeactivateUser(LicenseKeyUser):
    @task
    def activate_deactivate(self) -> None:
        key = random.choice(self.license_keys)
        payload = {"key": key, "organization_id": self.organization_id}
        with self.client.post(
            ACTIVATE_PATH,
            json={**payload, "label": "loadtest"},
            name="[License Keys] Activate",
            headers=self.headers,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"{response.status_code}: {response.text}")
                return
            activation_id = response.json()["id"]
            response.success()

        with self.client.post(
            DEACTIVATE_PATH,
            json={**payload, "activation_id": activation_id},
            name="[License Keys] Deactivate",
            headers=self.headers,
            catch_response=True,
        ) as response:
            if response.status_code == 204:
                response.success()
            else:
                response.failure(f"{response.status_code}: {response.text}")
