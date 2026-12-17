import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from hypothesis import settings

settings.register_profile("demo", deadline=None, max_examples=500)
settings.load_profile("demo")

ORACLE = Path(__file__).parent.parent / "lean" / ".lake" / "build" / "bin" / "oracle"


class Oracle:
    """The Lean model, compiled to an executable that answers one query per line."""

    def __init__(self) -> None:
        self.process = subprocess.Popen(
            [str(ORACLE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def ask(self, *words: int | str) -> list[int]:
        assert self.process.stdin
        assert self.process.stdout
        self.process.stdin.write(" ".join(map(str, words)) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline().strip()
        return [int(word) for word in line.split()]


@pytest.fixture(scope="session")
def oracle() -> Iterator[Oracle]:
    if not ORACLE.exists():
        pytest.skip(
            "Lean oracle not built: run `lake build` in dev/formal-verification/lean"
        )
    instance = Oracle()
    yield instance
    instance.process.kill()
