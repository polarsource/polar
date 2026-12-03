import pytest


def test_ci_gate_probe() -> None:
    pytest.fail("Deliberately failing: do failing server tests block merging?")
