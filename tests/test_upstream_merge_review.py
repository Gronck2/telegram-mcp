"""Regressions found in review of the upstream v3.5.36 merge into ours."""

import pytest

from telegram_mcp import runtime
from telegram_mcp.tools import events


@pytest.mark.asyncio
async def test_stacked_validate_id_keeps_outer_policy_targets(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "101,202")
    seen = {}

    @runtime.validate_id("chat_id")
    @runtime.validate_id("send_as", peer_subject=True)
    async def probe(chat_id, send_as, account=None):
        seen["targets"] = runtime._chat_policy_targets.get()
        return "ok"

    assert await probe(chat_id=101, send_as=202) == "ok"
    assert 101 in seen["targets"]


@pytest.mark.asyncio
async def test_title_rewrite_is_checked_against_topic_limit(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "-1000000000777:5")

    async def unresolved(item, access, account, subject=False, unresolved=None):
        unresolved.append(item)
        return False

    async def title(item, account):
        return -1000000000777

    monkeypatch.setattr(runtime, "_peer_item_allowed", unresolved)
    monkeypatch.setattr(runtime, "match_dialog_title", title)
    called = []

    @runtime.validate_id("chat_id")
    async def probe(chat_id, account=None):
        called.append(chat_id)
        return "acted"

    result = await probe(chat_id="Dev_News")
    assert not called, "a topic-limited chat named by title reached the tool"
    assert "acted" not in str(result)


@pytest.mark.asyncio
async def test_messages_after_batch_resolves_with_policy_target(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123")
    seen = []

    async def resolve(chat_id, client=None):
        seen.append(runtime._chat_policy_targets.get())
        raise runtime.ChatAccessDeniedError("denied")

    monkeypatch.setattr(events, "resolve_entity", resolve)
    monkeypatch.setattr(events, "get_client", lambda account=None: object())
    await events.get_messages_after_batch([{"chat_id": 123, "after_id": 0}])
    assert seen == [(123,)]


def test_rate_limit_classified_as_flood():
    error = runtime.TelegramRateLimitedError("+1", "history", 4.2)
    assert runtime.classify_error(error) == {"kind": "flood", "retry_after": 5}
