"""Suite-wide isolation: no test may read the project's .env or reach the real Anthropic API.

Everything here is applied to the process directly at import time, before any test module is
collected (importing advisor.api loads .env), and NOT through `monkeypatch`: a test calling
monkeypatch.undo() must fall back to this isolated state, not to the real one. Subprocesses
started by tests inherit the environment variables.
"""
import os
import socket

import pytest

# Drop any credential or endpoint inherited from the shell.
for _name in list(os.environ):
    if _name.startswith("ANTHROPIC_") or _name.lower() in ("http_proxy", "https_proxy", "all_proxy"):
        del os.environ[_name]

# python-dotenv makes every load_dotenv() call a no-op, here and in subprocesses.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
# Backstop, also inherited by subprocesses: an SDK client that is somehow built with a key
# talks to a closed local port instead of the real API.
os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:9"
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"
os.environ["HF_HUB_OFFLINE"] = "1"  # never download an embedding model

# Block outbound connections from this process and remember the attempts, because the SDK
# turns the raised error into an API error that a test might expect or swallow.
NETWORK_ATTEMPTS = []
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_getaddrinfo = socket.getaddrinfo


def _check(host, port):
    if host is None or (host in _LOOPBACK and port != 9):
        return
    NETWORK_ATTEMPTS.append((host, port))
    raise ConnectionRefusedError(f"network is blocked in tests: {host}:{port}")


def _guard_connect(sock, address):
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        _check(address[0], address[1])
    return _real_connect(sock, address)


def _guard_connect_ex(sock, address):
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        _check(address[0], address[1])
    return _real_connect_ex(sock, address)


def _guard_getaddrinfo(host, port, *args, **kwargs):
    _check(host.decode() if isinstance(host, bytes) else host, port)
    return _real_getaddrinfo(host, port, *args, **kwargs)


socket.socket.connect = _guard_connect
socket.socket.connect_ex = _guard_connect_ex
socket.getaddrinfo = _guard_getaddrinfo


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "smoke: a few quick checks of all seven majors: pytest tests -m smoke")


@pytest.fixture(autouse=True)
def network_attempts():
    """Fails any test that tried to reach the network."""
    NETWORK_ATTEMPTS.clear()
    yield NETWORK_ATTEMPTS
    assert NETWORK_ATTEMPTS == [], "a test tried to use the network"
