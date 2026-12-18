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


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "needs_local_socket: the test drives Streamlit, which opens a local "
        "socketpair for its event loop. Outbound connections stay blocked.")


@pytest.fixture(autouse=True)
def no_network(monkeypatch, request):
    """No test reaches the network.

    The default is to refuse the socket itself, which is the strongest form
    and the one almost every test runs under.

    A test that drives the Streamlit app cannot: Streamlit's event loop
    opens a local socketpair before any of our code runs, and refusing that
    stops the app from starting at all. Those tests are marked, and get the
    narrower block instead - a socket may exist, and `connect` still
    refuses, so nothing can reach an endpoint or be billed.
    """
    def refuse(*_args, **_kwargs):
        raise NetworkBlocked(
            "a test tried to open a socket; offline tests must not call out"
        )

    def refuse_connect(*_args, **_kwargs):
        raise NetworkBlocked(
            "a test tried to connect; offline tests must not call out"
        )

    monkeypatch.setattr(socket, "create_connection", refuse)
    if request.node.get_closest_marker("needs_local_socket"):
        monkeypatch.setattr(socket.socket, "connect", refuse_connect)
        monkeypatch.setattr(socket.socket, "connect_ex", refuse_connect)
    else:
        monkeypatch.setattr(socket, "socket", refuse)


@pytest.fixture(scope="session")
def reviews():
    return json.loads((FIXTURES / "video_reviews.json").read_text())


@pytest.fixture(scope="session")
def cases(reviews):
    return {case["id"]: case for case in reviews["cases"]}


@pytest.fixture(scope="session")
def columns(reviews):
    return reviews["observation_columns"]
