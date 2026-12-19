# Fork-only features (Gronck2/telegram-mcp, branch `ours`)

This fork carries features that are not proposed upstream. Upstream's own
documentation lives in [README.md](../README.md) and the rest of `docs/`; this
page covers only what the fork adds or changes. Decisions are recorded in
`docs/adr/`, task history in `docs/tasks/`.

## Message reading

`get_history` returns the newest `limit` messages, newest first. With `min_id` (only ids above it), `offset_id` (only ids below it, for paging backwards) and/or `since_date` (`YYYY-MM-DD`, 00:00 UTC) the response also has `has_more` and `next_offset_id`; repeat the call with `offset_id=next_offset_id` to continue. With several accounts and `account` omitted, each account's block carries its own paging fields, so pass `account` when paging. A message record has `"truncated": true` only when the server clipped its text at 16384 characters (the text then ends with `... [truncated]`); Telegram's own length limit is not flagged.

`get_messages_by_ids` reads several messages of one chat by a list of ids (1 to 100 distinct ints) and returns `{"results": [...], "missing_ids": [...]}`: the same records as `get_history` in request order, plus the ids that do not exist or were deleted. It is read-only and follows the read allowlists; it adds no reply context (use `get_message_context`).

## Contact aliases

`set_contact_alias` refuses any alias Telethon would read as a username, a numeric ID, a `+`-led phone or a self-reference (`reason: alias_shadows_real_identifier`), because an alias wins over Telethon's own lookup and would silently hijack the real `@bob`. Other phone spellings without `+` (`555 123 4567`) are accepted as aliases and then win over the phone lookup; under a chat allowlist such spellings never grant access by string anyway. That includes short Latin nicknames of 3-4 characters such as `bob`, `anna`, `ivan` or `john`, in both modes; use a distinct nickname such as `bob work`. While a chat allowlist is set, an older saved alias of that shape is ignored when resolving (the string stays the username); without an allowlist it keeps working as before.

## File path security: server roots are a ceiling

- Server roots are a ceiling for client MCP Roots. When any server root is
  configured (`TELEGRAM_ALLOWED_ROOTS` or CLI arguments), client Roots can only
  narrow them: a client root that equals, or lies inside, a server root is kept
  (and only the kept roots are effective). A client root that is an ancestor of
  a server root (for example `file:///`) or a symlink resolving outside is
  dropped, not clipped. If none of the client's roots survives, file tools are
  denied outright with a dedicated message, and
  `TELEGRAM_ALLOW_SERVER_ROOTS_FALLBACK` does not apply to that case. The same
  narrowing covers the bare-path recovery below. With no server roots, the
  client Roots decide as before, so on a shared HTTP/SSE deployment (the
  endpoint is unauthenticated) always set `TELEGRAM_ALLOWED_ROOTS`
  (optionally with `TELEGRAM_SERVER_ROOTS_ONLY=1`); the server logs a startup warning otherwise.
  See `docs/adr/0004-server-roots-ceiling-for-client-roots.md`.

## Chat access privacy: read and write allowlists

To restrict AI agents or MCP clients to specific chats only (preventing access to all private or corporate conversations), configure `TELEGRAM_ALLOWED_CHAT_IDS`:

```env
# Comma-separated list of allowed chat IDs (marked form) or usernames
TELEGRAM_ALLOWED_CHAT_IDS=12345678,-100123456789,-4567,@allowed_channel
```

Numeric IDs are matched exactly in Telegram's marked form, the same `chat_id` the tools return: a user is `12345678`, a basic group `-4567`, a channel or supergroup `-100123456789`. Users, basic groups and channels have separate ID namespaces, so the same bare number can be three unrelated chats; an entry is never widened to another type (allowing channel `-100123456789` does not allow user `123456789`). Write groups and channels with their `-`/`-100` prefix: a bare positive number only ever means a user.

### Separate read and write access

`TELEGRAM_ALLOWED_CHAT_IDS` grants both reading and writing. To give an agent different rights per chat, add one or both per-mode lists (same format):

```env
# Chats the agent may read: history, search, media, events
TELEGRAM_ALLOWED_READ_CHATS=-100123456789,-4567
# Chats the agent may change: send, edit, delete, react, pin, administer
TELEGRAM_ALLOWED_WRITE_CHATS=-100999999999
```

- A chat's read access is `TELEGRAM_ALLOWED_CHAT_IDS` plus `TELEGRAM_ALLOWED_READ_CHATS`; its write access is `TELEGRAM_ALLOWED_CHAT_IDS` plus `TELEGRAM_ALLOWED_WRITE_CHATS`. Write access does not imply read access, so a write-only chat can receive reports the agent cannot read back.
- **Fail closed:** once any of the three variables is set, both modes are restricted. Setting only `TELEGRAM_ALLOWED_READ_CHATS` makes the agent read-only on those chats and unable to write anywhere.
- A variable set to a non-blank value with no usable entry (`@`, `,`, `@,@`) denies every chat instead of counting as unset; empty or whitespace-only still means unset.
- `press_inline_button` and `vote_poll` need both read and write access to the chat. `join_chat_by_link` and `import_chat_invite` need write access to the invite's chat while any allowlist is set; an invite that does not reveal its chat before joining is refused.
- `*` (a bare token only; `@*` is not a wildcard) allows every chat for that list, in all three variables including `TELEGRAM_ALLOWED_CHAT_IDS`, e.g. `TELEGRAM_ALLOWED_READ_CHATS=*` with a narrow `TELEGRAM_ALLOWED_WRITE_CHATS` lets the agent read everything but post only to the listed chats.
- Each tool's mode follows its MCP annotations: read-only tools (the ones `TELEGRAM_EXPOSED_TOOLS=read-only` keeps) need read access, every other tool needs write access. `download_media`, `export_chat_history` and `export_unread_messages` only read the chat (they write local files) and need read access. `forward_message` / `forward_messages` need read access to `from_chat_id` and write access to `to_chat_id`; `vote_poll` needs both.
- Listings and incoming events (`list_chats`, `get_chats`, `search_global`, `get_drafts`, `wait_for_events`, the incoming feed) show readable chats only; a write-only chat is used by its ID.
- Only numeric IDs, `*`, usernames (`name`, `@name`, any case, `t.me/name` links, stored as the username) and phone numbers are accepted as entries. A phone entry is weak: chat checks ignore a user's `phone` field, so the entry only matches a `+`-led phone string given to a peer parameter (never a bare `555 123 4567`). A `+15551234567` string is always a phone, never the numeric ID 15551234567 (bare digits are IDs; anything else that Python's `int()` would accept, such as `1_000`, is not an ID). Use numeric user IDs instead. A phone string is resolved only from your contacts (a contact with that phone) or the session's phone cache, with or without an allowlist; if neither knows it, the lookup is refused and never falls back to a cached chat whose title happens to be `+15551234567`. The entries `self`, `@self` and `t.me/self` are ignored with a warning (Telethon reads `self` as your own account, not as a username): use your numeric own ID. Anything else (free text such as `my group`, invite links such as `t.me/+hash`, malformed handles such as `1abcd/`) is ignored: it matches nothing and one `WARNING: ignoring ...` line per entry is printed to stderr at startup. A variable whose entries are all ignored still counts as set, so it denies everything.
- Alias wording never matches an allowlist entry by string, and `set_contact_alias` refuses keys that Telethon reads as usernames (including 3-4 character Latin nicknames such as `bob`, `anna`); under an allowlist legacy aliases of that shape are ignored for resolution.
- Prefer numeric IDs over usernames: a username can be changed and later claimed by a different chat, an ID cannot.
- An allowlisted `@username` matches a chat or user by its primary username or by any active secondary (collectible) username. Deactivated usernames never match. When Telegram does not report an entity's secondary usernames, only its ID and primary username can match (fail closed). A username given to a lookup tool (`add_contact`, `get_full_user`, `get_bot_info`, `resolve_username`) is accepted only if the resolved peer holds it as its primary or active secondary username, so it never grants more than those two rules. Local alias wording never matches by string. A released username can be taken by someone else, who then inherits the entry: prefer numeric IDs.
- While an allowlist is set, an `@handle` given to a tool always resolves by username (cache hit, otherwise a username lookup on Telegram), never by the title or display name of a cached chat that merely carries the same text. Without an allowlist, tools that accept a chat title (for example `send_reaction("Family", ...)`) work as before. A handle-shaped string that cannot be a Telegram username (`abcde_`, `1abcde`, `ab__cde`, over 32 characters) is refused while an allowlist is set: use a numeric ID or a real username. Secondary (collectible) usernames cost one extra username lookup per call, because Telethon's session cache stores primary usernames only.

### What is enforced

When any chat allowlist is set:
- **`list_chats` / `get_chats`:** Only chats the agent may read are returned. Other conversations are not listed, and no tool shows their messages; a single peer can still be looked up by name and then shows only a public view (below).
- **Messaging & Chat Tools (`send_message`, `get_messages`, `get_chat`, `create_poll`, etc.):** Any attempt to use a chat without the needed access is rejected with a structured error message, e.g. `Write access to chat '<chat_id>' is restricted by privacy policy (TELEGRAM_ALLOWED_CHAT_IDS / TELEGRAM_ALLOWED_WRITE_CHATS)`.
- **Search & Drafts (`search_global`, `get_drafts`):** Global searches and draft listings omit unallowed conversations.
- **Contact, folder & group-admin tools:** a chat named by `contact_id` or `group_id` (`get_last_interaction`, `get_contact_chats`, `invite_to_group`, `promote_admin`, `demote_admin`) is checked like `chat_id`; `get_common_chats`, `get_contact_chats`, `get_direct_chat_by_contact` and `get_folder` leave unallowed chats out of their results; `create_folder` refuses `chat_ids` without write access.
- **Incoming Events:** Notifications and debounce feeds only process events from readable chats.

### Contacts, lookups and acting on users

A user is judged as their private chat: user `101` is allowed when `101` (or one of their usernames, see the matching rules above) is on the list for the needed mode.

- **Contact-book listings are refused while read access is restricted.** `list_contacts`, `search_contacts`, `export_contacts`, `get_contact_ids` and `get_blocked_users` return the privacy error and make no Telegram request when a chat allowlist is set and the effective read list has no `*`. With read access to every chat (`TELEGRAM_ALLOWED_READ_CHATS=*` or `TELEGRAM_ALLOWED_CHAT_IDS=*`) nothing is hidden, so they work even when the write list is narrow. `list_contact_aliases` lists only aliases whose contact is readable (matched by ID), without saying how many were left out.
- **Lookups of one named peer show a public view outside read access.** `resolve_username`, `get_full_user`, `get_bot_info`, `resolve_phone` and the users named in `get_privacy_settings` return only: `id`, `type` (user, bot, group, channel), first/last name or title, username(s), a bot flag and badges (verified, scam, fake, premium). Phone, bio, photos, last seen, birthday, personal channel, common-chats count, contact flags and bot descriptions are never shown for such a peer; inside read access the output is unchanged. `resolve_phone` still spends its lookup quota. `get_user_photos` and `get_user_status` have nothing public to show and are refused outside read access.
- **Acting on a user needs write access to their private chat:** `block_user`, `unblock_user`, `delete_contact`, `set_privacy_settings` (`allow_users`, `disallow_users`), `set_bot_commands`, `set_default_send_as` (`send_as`), `forward_message` (`send_as`), `set_contact_alias` (`chat_id`) and `add_contact` by username. `"me"` as a sender is always allowed.
- **Not gated:** `add_contact` by phone and `import_contacts` (any user details they return follow the public-view rule). `user_id` / `user_ids` of member tools inside an allowed chat (`ban_user`, `unban_user`, `remove_user`, `promote_admin`, `demote_admin`, `edit_admin_rights`, `get_member_admin_status`, `invite_to_group`) are not checked: the chat is, and a member need not be on any list.
- **`get_send_as`** is checked like any chat tool (read access to `chat_id`) but returns the sender identities Telegram offers for that chat, which can include channels that are not on the allowlist; use `set_default_send_as` (write access to the sender) to pick one.

If none of the three variables is set (or all are empty), the server operates in unrestricted mode (default), preserving 100% backward compatibility.


### Interaction with upstream access policies

Upstream's `TELEGRAM_BLOCKED_CHAT_IDS` (global blocklist), `<chat>:<topic>`
entries in `TELEGRAM_ALLOWED_CHAT_IDS` (forum-topic limits) and
`TELEGRAM_ALLOWED_FOLDERS` (folder chats) work on top of the read/write split:

- Folder chats and the chat part of `<chat>:<topic>` entries join
  `TELEGRAM_ALLOWED_CHAT_IDS`, so they grant read and write access.
- The blocklist refuses read tools before any allowlist check; write tools to a
  blocked chat still run but their response is redacted.
- A topic-limited chat is refused by every tool that cannot keep to topics.

## Docker: hardened shared server

Build the image with `docker build -t telegram-mcp:latest .`. The fork's hardening
(read-only root filesystem, dropped capabilities, server roots as the ceiling)
is applied like this:

### Shared server (recommended)

Run one long-lived container serving streamable HTTP, and point every MCP
client at it (see the Transports section of the README for client registration):

```bash
# The transcript cache bind mount must exist and be writable by uid 1000
# (appuser) before the first run; otherwise Docker creates it owned by root.
mkdir -p ./transcript_cache && sudo chown 1000:1000 ./transcript_cache

docker run -d --name telegram-mcp --restart unless-stopped \
  --env-file .env \
  -e MCP_TRANSPORT=http \
  -e MCP_HOST=0.0.0.0 \
  -e TELEGRAM_ALLOWED_ROOTS=/app/data/files \
  -e TELEGRAM_AUDIT_LOG=/home/appuser/.local/state/telegram-mcp/audit.log \
  -v telegram_files:/app/data/files \
  -v telegram_state:/home/appuser/.local/state \
  -v "$PWD/transcript_cache:/app/data/transcripts" \
  --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  -p 127.0.0.1:8765:8765 \
  telegram-mcp:latest
```

`TELEGRAM_ALLOWED_ROOTS` sets the server root that is the ceiling for client
MCP Roots (a client can only narrow it; see
`docs/adr/0004-server-roots-ceiling-for-client-roots.md`). Without it the
unauthenticated endpoint would trust whatever roots a client announces.

`MCP_HOST=0.0.0.0` binds inside the container so the published port works;
`-p 127.0.0.1:8765:8765` keeps the server reachable only from the local
machine — the endpoint is unauthenticated, so never publish it on a public
interface.

The bundled Compose file runs the same setup:

```bash
docker compose up --build -d
```

It also mounts `./transcript_cache` into the container at
`/app/data/transcripts` so the voice-transcription SQLite cache survives a rebuild instead of
living in the container's writable layer. Create it once, owned by the
container's `appuser` (uid 1000), before starting:

```bash
mkdir -p ./transcript_cache && chown 1000:1000 ./transcript_cache
```

## Second account in a separate container

One process serves one account here: `TELEGRAM_SESSION_STRING_<LABEL>`
multi-account mode is not used, so a second account runs as its own,
isolated container. It shares nothing with the first one: its own env file
(session string, allowlists), state and files volumes, transcript cache and
loopback port. Never put the first account's session string in it, and never
let both containers use the same string: Telegram revokes an auth key used from
two places at once.

1. Create the env file, readable only by you (`.env.*` is gitignored and
   excluded from the Docker build context):

   ```bash
   (umask 077; touch .env.orca)
   ```

2. Generate the second account's session string, logging in with that account
   (QR code from its phone):

   ```bash
   uv run session_string_generator.py --qr
   ```

   Leave the account label empty. When asked "Would you like to automatically
   update your .env file", answer **N**: "y" writes the new string into `.env`
   and replaces the first account's session. Put the string into `.env.orca`
   instead, together with the app credentials (the same `TELEGRAM_API_ID` /
   `TELEGRAM_API_HASH` as `.env` work) and any allowlists for this account:

   ```dotenv
   TELEGRAM_API_ID=...
   TELEGRAM_API_HASH=...
   TELEGRAM_SESSION_STRING=...
   ```

3. Add the service (e.g. in `docker-compose.override.yml`). It is a new service,
   not an `extends` of `telegram-mcp`, so it does not inherit `.env`:

   ```yaml
   services:
     telegram-mcp-orca:
       profiles: ["orca"]   # a plain `docker compose up` skips it
       build:
         context: .
         dockerfile: Dockerfile
         target: production
       container_name: telegram-mcp-orca
       env_file:
         - .env.orca
       environment:
         MCP_TRANSPORT: http
         MCP_HOST: 0.0.0.0
         # Setting these replaces the loopback-only default, so list loopback too.
         MCP_ALLOWED_HOSTS: "telegram-mcp-orca:*,127.0.0.1:*,localhost:*,[::1]:*"
         MCP_ALLOWED_ORIGINS: "http://telegram-mcp-orca:*,http://127.0.0.1:*,http://localhost:*,http://[::1]:*"
         TELEGRAM_SERVER_ROOTS_ONLY: "1"
         TELEGRAM_ALLOWED_ROOTS: /app/data/files
         TELEGRAM_AUDIT_LOG: /home/appuser/.local/state/telegram-mcp/audit.log
       ports:
         - "127.0.0.1:8766:8765"   # loopback only: the endpoint has no auth
       read_only: true
       tmpfs:
         - /tmp
       cap_drop:
         - ALL
       security_opt:
         - no-new-privileges:true
       volumes:
         - ./transcript_cache_orca:/app/data/transcripts
         - telegram_orca_state:/home/appuser/.local/state
         - telegram_orca_files:/app/data/files
       networks:
         - telegram-mcp-orca-net
       restart: unless-stopped

   volumes:
     telegram_orca_state:
     telegram_orca_files:

   networks:
     telegram-mcp-orca-net:
       external: true
   ```

   The second instance gets its own network, shared only with the containers
   that use this account, instead of joining `telegram-mcp-net`: on a shared
   network each instance could reach the other's unauthenticated endpoint, and
   every consumer of the first account could reach the second. Create it once
   with `docker network create telegram-mcp-orca-net`. Prepare the transcript
   directory once:
   `mkdir -p ./transcript_cache_orca && chown 1000:1000 ./transcript_cache_orca`
   (on Docker Desktop for macOS the chown is not needed). Start it with
   `docker compose --profile orca up -d --build --no-deps telegram-mcp-orca`.

4. Connect a host-side agent (for example one running in Orca) over streamable
   HTTP at `http://127.0.0.1:8766/mcp`:

   ```bash
   claude mcp add --transport http telegram-orca http://127.0.0.1:8766/mcp
   codex mcp add telegram-orca --url http://127.0.0.1:8766/mcp
   ```

   The default allowed hosts (`127.0.0.1:*`, `localhost:*`, `[::1]:*`) already
   accept this. For a client that only speaks the legacy transport, set
   `MCP_TRANSPORT: sse` and use `http://127.0.0.1:8766/sse` instead. Any local
   process can reach the port; to require a token, set `TELEGRAM_MCP_HTTP_TOKEN`
   in `.env.orca` and send `Authorization: Bearer <token>`.

5. Connect a container (for example jeeves): add `telegram-mcp-orca-net` to its
   service's `networks` and declare it `external: true` in its compose file,
   then use `http://telegram-mcp-orca:8765/mcp` (the container port, not 8766).
   The transport is streamable HTTP, not SSE: a Claude Agent SDK client uses
   `McpHttpServerConfig(type="http", url=...)`, a Python MCP client
   `mcp.client.streamable_http.streamablehttp_client`. A container that joins
   after the server started can also be attached live with
   `docker network connect telegram-mcp-orca-net <container>`.

## Structured tool errors

By default a failed tool call reaches the client as a normal result whose text
says "An error occurred ...". Set `TELEGRAM_STRUCTURED_ERRORS=1` (default off)
to make failures machine-readable without changing any text:

| Variable | Effect |
|---|---|
| `TELEGRAM_STRUCTURED_ERRORS` | `1` marks failed calls `isError: true` and adds `_meta["telegram-mcp/error"]` |

```json
{"isError": true, "_meta": {"telegram-mcp/error": {"kind": "flood", "retry_after": 30}}}
```

`kind` is one of `invalid_argument`, `not_found`, `private`,
`forbidden_allowlist` (refused by this server's chat allowlist), `flood`
(`retry_after` in seconds when Telegram says), `timeout` and `internal`.
`rpc_error` carries Telegram's constant error name (for example
`CHAT_ADMIN_REQUIRED`, folded into `private`); `needs_user: true` marks an
ask-the-user alias prompt (kind `invalid_argument`). For read-only tools fanned
out over several accounts, `isError` is true only if every account failed with
a handled error, and `accounts` lists each failing account's kind. An escaped
exception from any one account fails the whole call (fail-fast, as before): the
failing account is recorded before the error propagates; accounts still running
at that moment are not listed. Success results and error text
are unchanged, and `_meta` never contains chat names, identifiers or message
text. See `docs/adr/0003-structured-tool-errors.md`.

Fallback kinds for Telegram RPC errors outside the curated sets: any
`FloodError` (FloodWait, FloodPremiumWait, FloodTestPhoneWait, ...) is `flood`
with `retry_after`; other 400-class errors are `invalid_argument`, 403-class
errors are `private`, everything else is `internal`; `rpc_error` always carries
the constant name (at most 64 characters). FastMCP's own rejections (arguments
failing schema validation, unknown tool) are `invalid_argument`; any other failure
that nothing recorded is classified from its cause (`internal` when generic).

Coverage: every failure that goes through `log_and_format_error`, the account
and allowlist guards, the timeout, and the tools' early-return refusals
(with or without an "Error:" prefix) are recorded, by their meaning: bad input,
missing object, missing rights, allowlist, internal. This includes the file-path
security refusals (`invalid_argument`), expired or invalid invites (`not_found`),
the `resolve_phone` rate limit (`flood` with `retry_after`; a broken limiter
configuration is `internal`), and every Telegram RPC error a tool catches (kind
and `rpc_error` come from the classifier, except these context overrides: `BOT_RESPONSE_TIMEOUT` is
`timeout`, a send-as Premium requirement is `private`, `PEER_FLOOD` is `flood`, and a target not in the
chat (`remove_user`, admin-rights patching) is `not_found`, or `private` for your own account; `USER_NOT_MUTUAL_CONTACT` and
`USER_IS_BLOCKED` are `private`). Known gaps, left as plain successes on purpose:
the JSON refusals of `premium_required_result` (`send_message`, `edit_message`,
`transcribe_voice`), the `saved: false` payloads of `set_contact_alias`, empty
results ("No ... found", page 1 of nothing), idempotent no-ops ("already ...")
and per-item errors inside a successful payload. Any other plain-text refusal
added later stays a success until it calls `record_tool_error`.

