"""The suite's guard rails (tests/conftest.py): no .env, no key, no network.

Assertions compare booleans only, so a failure can never print a key.
"""
import os
import socket
import subprocess
import sys
from pathlib import Path

import dotenv
import pytest

ROOT = Path(__file__).resolve().parents[1]


def key_present():
    return "ANTHROPIC_API_KEY" in os.environ


def test_project_dotenv_is_not_loaded_in_process():
    loaded = dotenv.load_dotenv(ROOT / ".env", override=False)
    assert loaded is False
    import advisor.api  # noqa: F401  (loads .env on import, per the spec)
    present = key_present()
    assert present is False


def test_subprocess_cannot_load_project_dotenv():
    code = ("import os, advisor.api\n"
            "print('ANTHROPIC_API_KEY' in os.environ)\n")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       cwd=str(ROOT), timeout=120)
    assert p.returncode == 0
    assert p.stdout.strip().splitlines()[-1] == "False"


def test_sdk_client_is_pointed_at_a_closed_local_port():
    import anthropic
    client = anthropic.Anthropic(api_key="sk-ant-not-a-real-key")
    assert str(client.base_url).rstrip("/") == "http://127.0.0.1:9"


@pytest.mark.parametrize("address", [("192.0.2.1", 443), ("127.0.0.1", 9)])
def test_outbound_connections_are_blocked_and_recorded(network_attempts, address):
    with socket.socket() as s, pytest.raises(ConnectionRefusedError, match="blocked in tests"):
        s.connect(address)
    assert network_attempts == [address]
    network_attempts.clear()


def test_name_resolution_of_the_api_host_is_blocked(network_attempts):
    with pytest.raises(ConnectionRefusedError, match="blocked in tests"):
        socket.getaddrinfo("api.anthropic.com", 443)
    network_attempts.clear()
