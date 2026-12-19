"""Shared pytest setup for import-time Telegram configuration."""

import os

import pytest

os.environ.setdefault("TELEGRAM_API_ID", "12345")
os.environ.setdefault("TELEGRAM_API_HASH", "dummy_hash")
os.environ.setdefault("TELEGRAM_SESSION_NAME", "test_session")


@pytest.fixture
def setup_file_sender(tmp_path, monkeypatch):
    """Use the supplied Telegram client and return the allowed directory of test files."""
    from telegram_mcp import runtime
    from telegram_mcp.tools import media

    root = (tmp_path / "root").resolve()
    root.mkdir()
    for name in ("shot.png", "one.png", "two.png"):
        (root / name).write_bytes(b"png")

    async def resolve_entity(chat_id, cl):
        return f"entity:{chat_id}"

    monkeypatch.setattr(runtime, "SERVER_ALLOWED_ROOTS", [root])
    monkeypatch.setattr(media, "resolve_entity", resolve_entity)

    def setup(client):
        monkeypatch.setattr(media, "clients", {"default": client})
        monkeypatch.setattr(media, "get_client", lambda account=None: client)
        return root

    return setup


@pytest.fixture
def transcript_cache_dir(tmp_path, monkeypatch):
    """Isolated, per-test SQLite transcript cache directory."""
    d = tmp_path / "transcripts"
    monkeypatch.setenv("TELEGRAM_TRANSCRIPT_CACHE_DIR", str(d))
    return d


@pytest.fixture(autouse=True)
def _clear_local_account_settings(monkeypatch):
    """Keep local account checks, dialog preferences and live grants out of test clients."""
    monkeypatch.delenv("TELEGRAM_DIALOG_METADATA", raising=False)
    monkeypatch.delenv("TELEGRAM_LOCAL_STREAM_GRANT", raising=False)
    for key in list(os.environ):
        if key.startswith("TELEGRAM_EXPECTED_USERNAME"):
            monkeypatch.delenv(key, raising=False)


# Every blocked address of the running test. Production code swallows the guard's
# RuntimeError (broad ``except Exception``), so teardown fails the test instead.
_BLOCKED_CONNECTS: list = []


def _assert_loopback(address):
    """Raise unless ``address`` (host, port, ...) names a loopback host."""
    import ipaddress

    host = address[0] if isinstance(address, (tuple, list)) and address else address
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    try:
        if ipaddress.ip_address(str(host).split("%")[0]).is_loopback:
            return
    except ValueError:
        if host in ("localhost", "testserver"):
            return
    _BLOCKED_CONNECTS.append(address)
    raise RuntimeError(f"Test attempted a real network connection to {address!r}")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    """Fail loudly if a test tries to reach a non-loopback host (e.g. Telegram DCs).

    Tests must never hit real Telegram; a missing ``ensure_connected`` patch would
    otherwise only show up as a slow connection attempt. Loopback stays allowed.
    """
    import socket

    _BLOCKED_CONNECTS.clear()

    def guarded(real):
        def wrapper(self, address):
            if self.family != getattr(socket, "AF_UNIX", None):
                _assert_loopback(address)
            return real(self, address)

        return wrapper

    monkeypatch.setattr(socket.socket, "connect", guarded(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guarded(socket.socket.connect_ex))
    yield _BLOCKED_CONNECTS
    blocked = list(_BLOCKED_CONNECTS)
    _BLOCKED_CONNECTS.clear()
    if blocked:
        pytest.fail(f"Test tried real network connects (blocked, but swallowed?): {blocked!r}")


@pytest.fixture(autouse=True)
def _reset_floodgate():
    """Empty the shared floodgate buckets between tests so calls recorded in
    one test never defer a tool call in another."""
    from telegram_mcp import runtime

    yield
    runtime._FLOOD_SEEN.set(False)  # direct report_flood calls otherwise leak
    if runtime._floodgate_gate is not None:
        runtime._floodgate_gate.reset()
    if runtime._floodgate_breaker is not None:
        runtime._floodgate_breaker.reset()


@pytest.fixture(autouse=True)
def _isolated_event_subscriptions(tmp_path, monkeypatch):
    """Never load or write the developer's real webhook subscription state."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("TELEGRAM_MCP_HTTP_TOKEN", raising=False)
