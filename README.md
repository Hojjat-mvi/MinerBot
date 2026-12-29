# MinerBot

Persian Telegram product catalog and FAQ bot using polling and async python-telegram-bot.
Requires Python 3.10 or newer; developed and tested with Python 3.11.

## Run locally

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
```

If `.env` does not exist, copy `.env.example` to `.env`. Set `BOT_TOKEN` to your
existing bot's token. Optional settings are `REQUIRED_CHANNEL_ID` and `CHANNEL_URL`.
Environment variables take precedence over `.env`.

```bash
python bot.py
```

Open the same bot in Telegram and send `/start`. Keep the process running; stop
with Ctrl+C and restart after code changes. Only one polling instance may use the
token. Add the bot as a channel administrator for reliable membership checks.
Polling requires outbound access to Telegram, with no exposed ports or public IP.

## Project layout

| Path | Responsibility |
| --- | --- |
| `bot.py`, `ticket_api.py` | Telegram polling and website ticket service entry points |
| `minerbot/application.py`, `config.py` | Bot setup, handler registration, and environment settings |
| `minerbot/handlers.py`, `commands.py`, `navigation.py` | Routing for buttons and commands, plus home and help screens |
| `minerbot/catalog_views.py`, `catalog.py`, `content.py` | Product cards, financial details, and Persian catalog content |
| `minerbot/trade.py`, `member_services.py` | Trade menus, phone registration, reports, and account details |
| `minerbot/eligibility.py`, `xt.py`, `rewards.py` | XT UID conversation, affiliate API checks, and VIP invitations |
| `minerbot/broadcasts.py`, `channel_setup.py` | Admin broadcasts and private channel setup |
| `minerbot/keyboards.py`, `presentation.py`, `telegram_ui.py` | Keyboards, Persian HTML rendering, and shared Telegram helpers |
| `minerbot/database.py`, `contacts.py` | SQLite schema, migrations, and persistent bot records |
| `asset/`, `tests/` | Local photos and videos, and offline regression tests |
| `requirements.txt`, `requirements.lock` | Direct runtime dependencies and the pinned dependency tree |

## Offline tests

```bash
python -m unittest -v
python -m pip check
```

Tests use mocked Telegram calls and local SQLite databases. They include
ticket request validation and duplicate delivery checks.
Live Telegram connectivity and channel permissions need a manual check.

## Telegram interface

The catalog combines a persistent bottom menu with native inline detail buttons,
with blue product choices and green primary actions. Telegram clients control button transparency, blur, and theme;
the bot cannot apply CSS or custom glass materials. Older clients may ignore
button colors. Product cards include short Persian specifications, price, monthly
income estimate, and navigation. Existing models use local photos; the 10-channel
model currently uses a text card because no local photo has been downloaded.
If a configured photo file is unavailable, the bot shows the text card and the same detail buttons.
Buttons on older messages continue to work.

Persian messages use HTML headings and Unicode direction marks. Latin terms
and phone numbers are isolated to preserve reading order. Check the visual
result on your Telegram clients; the API has no paragraph-alignment setting.
Restart the process and send `/start` or `/menu` to restore the persistent bottom
keyboard and see the new interface. Old messages retain their original keyboards.

## Catalog figures

Source: https://ahuraminer.com/products/lightning-nodes (checked 2026-10-27).
This is a local snapshot, not an automatic website sync. Update the product data
in `minerbot/content.py` when the source changes. All cards, detail views, and the
comparison screen render from the same numeric fields.

| Channels | Catalog price (USDT) | Site monthly income estimate (USD) |
| --- | ---: | ---: |
| 2 | 1020 | 50 |
| 4 | 1400 | 75 |
| 6 | 4050 | 250 |
| 10 | 6750 | 410 |

The source labels these catalog figures provisional. Prices are already in USDT;
income is given in USD on the source. The bot labels income as an approximate
USDT equivalent assuming 1 USD ≈ 1 USDT, before expenses, rather than implying
a guaranteed payout in USDT. No exchange-rate API is used. Old prices, stock
claims, and income figures have been replaced.

Use the bottom-menu price/income button to compare all four models. `/menu` and
the Home action restore the persistent keyboard if the user has hidden it.

## Deploy through Git

Follow [DEPLOY.md](DEPLOY.md) to clone this repository on your ParsPack VPS and
run it with Docker Compose. Updates use `git pull --ff-only origin main` followed
by `docker compose up -d --build bot`. Configure `.env` directly on the VPS;
secrets and local virtual environments are not tracked. Stop local polling before
starting the server instance. The website requires no port/proxy changes.

Required membership includes the primary `REQUIRED_CHANNEL_ID` and the comma-separated
usernames in `ADDITIONAL_CHANNEL_IDS` (default: `@ahurafinance`). Make the bot an
administrator in every required channel. Users must join all listed channels.

## Two-section menu and XT eligibility

The first menu offers only **Lightning nodes** and **Trade with Ahuramine**.
The existing device menu is inside Lightning nodes; Home and `/menu` return to
the two-section menu. Both channel-membership requirements still apply.

XT verification is optional. The catalog works without XT configuration. Add
the following to your local or server `.env` when the affiliate account is ready:

```dotenv
XT_API_KEY=
XT_API_SECRET=
XT_REFERRAL_CODE=
```

Use credentials from Ahuramine's own XT affiliate account with access to the
referral query endpoints. End users supply only their numeric XT UID. The bot
never asks them for passwords, API keys, or funds. These credentials are sent
only to `https://api.xt.com`, with signed GET requests and redirects disabled.
No XT trade, transfer, or withdrawal API is implemented. If any setting is
missing, the trade screen clearly reports that verification is not yet active.

The user chooses Trade room → Free subscription → Check account → enters their UID. The bot:

1. Calls `GET /v4/referal/invite/check` with that UID.
2. Calls `GET /v4/referal/invite/single/user/info` and compares
   `registerInviteCode` with the configured exact referral code. This extra
   endpoint is necessary because the first endpoint returns only a boolean.
3. Checks the account's current total `balance` in USDT. Exactly 100 qualifies
   for the balance requirement.
4. Looks for an executed futures trade in XT's available history since the
   account registered. The initial check uses windows of at most 90 days,
   starting with the most recent. Spot trades and unfilled orders do not count.

Missing fields, wrong UIDs, invalid data, API errors, and timeouts never
approve eligibility.

Checks use a 15-second per-Telegram-user cooldown and shared request pacing.
Telegram input is handled in private chats only. No exact balances,
financial records, or credentials are sent to Telegram or written to bot logs.
UID entry expires after 10 minutes and is cancelled by navigation.

The XT API checks the submitted UID; it cannot prove account ownership. VIP
admission automatically binds each eligible UID to its first successful claimant. No exchange trading or fund-transfer operations
are implemented.

Before rollout, verify that the configured affiliate key can query both new
endpoints using a known test UID. The balance and futures rules have offline
coverage with synthetic XT responses.

API references:
- https://doc.xtfarsi.site/docs/Referral%20Commission/Referral%20Commission/CheckIfTheUserIsInvited
- https://doc.xt.com/docs/Referral%20Commission/Referral%20Commission/QueryUserBalance
- https://doc.xt.com/docs/Referral%20Commission/Referral%20Commission/QuerySubUserFuturesTrades
- https://doc.xt.com/docs/Referral%20Commission/Referral%20Commission/QueryUserInformation
- https://doc.xt.com/docs/Referral%20Commission/Access%20Description/SignatureGeneration

### Phone Back button and keyboard dismissal

Both reply menus set `is_persistent=False`, so Telegram can hide them. The menu
buttons remain available via the keyboard icon or `/menu`. Rebuild the Docker
container and send `/menu` to replace the old persistent markup on the client.
The phone Back button is handled by Telegram, not by bot callbacks; the first
press may dismiss an open keyboard before another press leaves the chat.

Set `XT_REFERRAL_URL` to show the registration button in the trade screen.
The configured registration link is https://www.xtfarsi.net/ref/7YX74I.

Deployment review (2026-10-29): exact threshold arithmetic and credential redaction
are covered by regression tests. See `DEPLOY.md` for the ParsPack/root workflow.

## Secure private-channel rewards

Shared invite delivery has been removed. Configure `XT_REWARD_CHANNEL_ID` with
the private channel's numeric `-100...` ID and `TRADE_ADMIN_IDS` with trusted
admin Telegram user IDs (comma-separated). The bot must be channel administrator
with Invite Users permission. `XT_REWARD_CHANNEL_URL` is legacy and is never sent.
Revoke the previously shared invite in Telegram; existing messages cannot be
made safe merely by deploying new code. Review already admitted members manually.

After the user submits a UID once, a fresh successful XT check automatically
claims it for that Telegram account in a transaction. The database permits only
one UID per Telegram account and one Telegram account per UID. No admin approval,
`/approveuid` command, or repeated UID submission is required in the normal flow.
Existing eligible contact rows are not preassigned: the first successful live
claim wins. Existing bindings remain valid, including earlier admin-approved ones.

This is explicitly a first-successful-claim policy, not proof of exchange account
ownership. Users are responsible for keeping their UID private. If another person
knows an unclaimed eligible UID, they can claim it first; the API cannot resolve
that ownership dispute. A claimed UID cannot be reassigned through a public command.

The bot immediately creates a 10-minute join-request link, stores only its hash,
and associates it with the claimant's Telegram ID. No manual review is involved.
At first admission it rechecks phone registration, binding, both public channels, and
XT referral, total balance, and futures conditions. Forwarded, expired, unknown, consumed, or replaced
links do not authorize another user. A wrong user's request does not consume
the intended recipient's link. Missing configuration or API failures never fall
back to the legacy shared link. Consumed links are revoked where Telegram allows.

Only links recorded by this flow are auto-approved in the configured channel.
Other join requests are declined; coordinate manual paid admissions separately.
Other admins must not distribute automatic-entry links or approve unverified
users. The bot cannot prevent another channel admin from bypassing these controls.

### Weekly VIP reviews

The first successful free-VIP claim starts a seven-day review window.
Existing UID bindings with a registered phone start their first window on
migration. Reviews run for tracked users who are still in the configured VIP
channel. Each review checks the current total balance and looks for a futures
trade after the previous completed check. An XT or Telegram error retries
after an hour and preserves the previous result and activity window.

Configured Telegram admins can use `/vipreview` in a private chat to see the
latest confirmed flags. A later successful week clears the flag. The bot
does not automatically remove members. Weekly review stores the check time
and reason without storing balances or trade details.

Once Telegram confirms the bot approved a member into the configured VIP
channel, the free VIP screen offers a one-tap personal rejoin link. The bot
uses the original bound UID automatically. Phone registration and public
channel membership still apply. Rejoins skip XT checks even if a weekly
review is flagged. Weekly monitoring resumes with the previous history
and due date. Old used links do not establish that Telegram approved a join.

Deleting a phone invalidates pending invitations and ownership requests but
preserves reward bindings, weekly review state, and rate-limit records to
prevent UID reuse and reset abuse. This retained security record is disclosed in the registration/deletion
messages. It is included in the same private SQLite volume and its backups.

## Trade phone registration

Trade entry requires consent-based Telegram contact sharing in a private chat.
The contact's `user_id` must match the sender; typed numbers, other people's
contacts, expired requests, and unsolicited contacts are not saved. Registration
lasts across restarts. Public-channel membership remains required. Lightning
catalog access does not require a phone number. Existing users register once on
their next trade entry; there is no database of prior phones to migrate.

The SQLite database stores Telegram user ID, normalized international phone,
consent/update timestamps, and the submitted XT UID with its latest check status. `/deletephone` removes the contact record and gates
trade entry again. The bot attempts to delete the contact message after saving;
Telegram may prevent message deletion. Bot-database deletion does not erase any
copies already retained by Telegram or previous operator backups.

Docker mounts the named `bot_data` volume at `/app/data`. The database is
`/app/data/contacts.sqlite3`, owned by the non-root bot user with mode 600.
Source-only runs default to `data/contacts.sqlite3`; optional `DATA_DIR` changes
that location. Local databases are excluded from Git and the Docker build context.
Numbers are not included in normal bot logs or echoed back in chat. The database
is not encrypted by the app: restrict host/backup access and protect VPS storage.

Do not use `docker compose down -v` or remove the `minerbot_bot_data` volume:
that deletes the contact database. Keep encrypted access-controlled backups;
stop the bot while copying its database to obtain a consistent backup. There is
no public phone-list/export endpoint. Administrators with server access can
manage the SQLite database directly; do not publish it or commit it to Git.

## Subscription navigation and saved exchange UIDs

Trade-room menu order: دریافت اشتراک → برآیند معاملات → آموزش کار با صرافی XT.
The subscription submenu contains عضویت رایگان کانال VIP and اشتراک با پرداخت هزینه.
The results screen lets users choose between the available trade reports.

A valid submitted XT UID is saved on the registered contact row before its API
check, together with the latest result (`submitted`, `unavailable`, `not_referred`,
`below_threshold`, `no_futures_trade`, or `eligible`) and last check-attempt time. A new UID replaces
the previous one for that Telegram account. No raw financial records are stored.
These are self-reported UIDs, not verified account ownership. API errors remain
unavailable and never approve rewards. The user is informed before UID entry.

Existing SQLite phone databases migrate automatically by adding nullable UID
columns, without replacing phone rows. Back up the database before deploying a
schema change. `/deletephone` deletes the contact row and pending admission rights; durable reward bindings remain to prevent reuse.
The existing persistent Docker volume and backup requirements still apply.

### Trade performance and trade support

The performance screen displays the supplied 45-day report with a bold period
heading; it is manually maintained content, not a live exchange performance feed.
Trade support has a single destination, `@Ahurasupport_trading`, including the
paid-subscription screen, account-check screens, and trade-specific errors.
Existing support/sales contacts are retained only in the Lightning section.
Configure secure VIP admission with `XT_REWARD_CHANNEL_ID` and `TRADE_ADMIN_IDS`
on each running machine. Legacy shared invites are never distributed.

Private-channel ID discovery: use `/help`, configure `TRADE_ADMIN_IDS`, then
`/channelid` and publish its one-time setup code in the channel. See `DEPLOY.md`.
Forwarding is not required; the bot reports the ID privately to the authorized admin.

## Native Telegram command menu

Startup registers the native commands Menu button for private chats with Persian
labels: `/menu`, `/trade`, `/nodes`, `/support`, `/help`, `/deletephone`.
`/start` still welcomes users but is omitted from the list to avoid duplicating
`/menu`. `/help` also shows the sender's Telegram ID, replacing `/myid`.
`/channelid` remains an admin-only setup command and is not advertised to users.
`/approveuid` is removed. Unknown commands return a helpful Menu/Help prompt.

Trade and node commands keep membership checks; trade also requires phone
registration. Help, support, and deletion remain accessible without joining.
Navigation commands cancel pending UID/contact input. Telegram controls the Menu
button's appearance, color, and localization. A temporary registration error is
logged without stopping the bot; the command handlers still work when typed.
These settings take effect after deploying and restarting the bot.

## Admin text broadcasts

Configured `TRADE_ADMIN_IDS` may privately send `/broadcast Your message`, or
reply to a text message with `/broadcast`. The bot privately previews the exact
outgoing text and shows the current audience count. Nothing is broadcast until
the same admin presses Confirm. Drafts expire after ten minutes. `/broadcaststatus`
shows the latest job; `/cancelbroadcast` stops the admin's active job (messages
already sent cannot be recalled). Admin commands are hidden from the public menu.

Users who interact in private chats are recorded by Telegram ID. Existing phone
registrations are seeded once; people who never interacted or whose IDs were
never saved cannot be reached. `/stop` disables broadcasts without disabling bot
services; `/subscribe` or `/start` re-enables them. Normal menu interaction does
not undo opt-out. Each broadcast includes an opt-out reminder. Blocked users are
unsubscribed automatically. Phones and XT UIDs are not included in broadcast jobs.

Recipients and delivery status are stored in the private SQLite volume. Delivery
is paced and Telegram rate-limit responses are respected. A restart/shutdown
interrupts the job; it does not silently resume or resend uncertain deliveries.
Network timeouts can mean Telegram accepted a message: these are marked uncertain
and not retried automatically. Review counts before composing another broadcast.
Text-only broadcasts are implemented; photos/videos are not yet supported.
Broadcast bodies are cleared after completion/interruption/cancellation. Recipient
IDs/statuses remain for operational reporting and must be covered by backup and
retention policies. This code has not been live-tested or deployed yet.

### Member services

- `/account`: private Telegram ID, masked registered phone, saved XT UID and cached eligibility result/time. This does not assert current VIP membership or payment status.
- `/performance` and the trade performance button open the report picker. The September and October option shows the manually maintained 45-day report from `minerbot/content.py`.
