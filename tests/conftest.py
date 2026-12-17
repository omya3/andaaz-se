"""Shared test setup.

Every test in this directory runs with the network switched off at the
socket layer. That is not belt and braces - it is the only way to be sure a
test is measuring the decision logic and not quietly reaching an AWS
endpoint, and it makes an accidental billed call impossible to miss.
"""
import json
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "tests" / "fixtures"


class NetworkBlocked(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise NetworkBlocked(
            "a test tried to open a socket; offline tests must not call out"
        )
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture(scope="session")
def reviews():
    return json.loads((FIXTURES / "video_reviews.json").read_text())


@pytest.fixture(scope="session")
def cases(reviews):
    return {case["id"]: case for case in reviews["cases"]}


@pytest.fixture(scope="session")
def columns(reviews):
    return reviews["observation_columns"]
