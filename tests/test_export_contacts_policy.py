"""Regression tests for chat access policy enforcement in export_contacts."""

import json
from types import SimpleNamespace

import pytest
from telethon.tl.types import User

from telegram_mcp import folder_allowlist, runtime
from telegram_mcp.tools import contacts


@pytest.fixture(autouse=True)
def clean_policy(monkeypatch):
    monkeypatch.delenv("TELEGRAM_ALLOWED_CHAT_IDS", raising=False)
    monkeypatch.delenv("TELEGRAM_BLOCKED_CHAT_IDS", raising=False)
    monkeypatch.delenv("TELEGRAM_ALLOWED_FOLDERS", raising=False)
    monkeypatch.setattr(runtime, "ALLOWED_CHAT_IDS", None)
    monkeypatch.setattr(folder_allowlist, "_members", {})
    folder_allowlist._parse_folder_ids.cache_clear()


def _install_fake_contacts(monkeypatch, users):
    class FakeContactsClient:
        async def __call__(self, request):
            return SimpleNamespace(users=users)

    async def fake_connected(client):
        pass

    monkeypatch.setattr(contacts, "get_client", lambda account=None: FakeContactsClient())
    monkeypatch.setattr(contacts, "ensure_connected", fake_connected)


@pytest.mark.asyncio
async def test_export_contacts_returns_all_without_policy(monkeypatch):
    users = [
        User(id=101, first_name="Alice", username="alice", phone="1111111"),
        User(id=202, first_name="Bob", username="bob", phone="2222222"),
    ]
    _install_fake_contacts(monkeypatch, users)

    result = json.loads(await contacts.export_contacts(account=None))

    assert [u["id"] for u in result] == [101, 202]


@pytest.mark.asyncio
async def test_export_contacts_respects_blocklist(monkeypatch):
    users = [
        User(id=42, first_name="Hidden", username="hidden", phone="4444444"),
        User(id=43, first_name="BlockedByName", username="secret_user", phone="5555555"),
        User(id=44, first_name="Visible", username="visible", phone="6666666"),
    ]
    _install_fake_contacts(monkeypatch, users)
    monkeypatch.setenv("TELEGRAM_BLOCKED_CHAT_IDS", "42,@SECRET_USER")

    result = json.loads(await contacts.export_contacts(account=None))

    assert [u["id"] for u in result] == [44]
    raw = json.dumps(result)
    assert "Hidden" not in raw
    assert "BlockedByName" not in raw


# Fork (docs/fork-features.md): contact-book listings are refused while read access is
# restricted (no "*" on the read list), instead of being filtered; the blocklist alone
# still filters.
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "env",
    [
        {"TELEGRAM_ALLOWED_CHAT_IDS": "101,@carol"},
        {"TELEGRAM_ALLOWED_CHAT_IDS": "101,202", "TELEGRAM_BLOCKED_CHAT_IDS": "@bob"},
        {"TELEGRAM_ALLOWED_FOLDERS": "2"},
        {"TELEGRAM_ALLOWED_CHAT_IDS": "101"},
    ],
)
async def test_export_contacts_refused_while_read_access_is_restricted(monkeypatch, env):
    users = [
        User(id=101, first_name="Alice", username="alice", phone="1111111"),
        User(id=202, first_name="Bob", username="bob", phone="2222222"),
    ]
    _install_fake_contacts(monkeypatch, users)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(folder_allowlist, "_members", {"default": frozenset({101})})

    result = await contacts.export_contacts(account=None)

    assert "restricted" in result
    assert "Alice" not in result and "1111111" not in result


@pytest.mark.asyncio
async def test_export_contacts_read_wildcard_still_applies_blocklist(monkeypatch):
    users = [
        User(id=101, first_name="Alice", username="alice"),
        User(id=202, first_name="Bob", username="bob"),
    ]
    _install_fake_contacts(monkeypatch, users)
    monkeypatch.setenv("TELEGRAM_ALLOWED_READ_CHATS", "*")
    monkeypatch.setenv("TELEGRAM_BLOCKED_CHAT_IDS", "@bob")

    result = json.loads(await contacts.export_contacts(account=None))

    assert [u["id"] for u in result] == [101]
