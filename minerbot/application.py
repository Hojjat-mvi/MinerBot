"""Application construction and polling entry point."""

import logging

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatJoinRequestHandler,
    CommandHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

from .broadcasts import (
    broadcast_callback,
    broadcast_command,
    broadcast_status,
    cancel_broadcast_command,
    remember_user,
    shutdown_broadcasts,
    stop_broadcasts,
    subscribe,
)
from .channel_setup import channel_id_command, discover_channel_id
from .commands import configure_command_menu, help_command, nodes_command, support_command, trade_command, unknown_command
from .config import Settings, load_settings
from .contacts import ContactStore
from .handlers import callback_handler, handle_messages
from .logging_setup import configure_logging
from .member_services import account_command, performance_command
from .navigation import handle_error, menu, start
from .rewards import reward_join_request
from .trade import delete_phone, handle_contact
from .vip_reviews import start_weekly_reviews, stop_weekly_reviews, vip_review_command
from .xt import XTVerifier

PRIVATE_COMMANDS = {
    "start": start,
    "menu": menu,
    "trade": trade_command,
    "nodes": nodes_command,
    "support": support_command,
    "account": account_command,
    "performance": performance_command,
    "help": help_command,
    "deletephone": delete_phone,
    "stop": stop_broadcasts,
    "subscribe": subscribe,
    "channelid": channel_id_command,
    "broadcast": broadcast_command,
    "broadcaststatus": broadcast_status,
    "cancelbroadcast": cancel_broadcast_command,
    "vipreview": vip_review_command,
}


async def initialize_runtime(application: Application) -> None:
    application.bot_data["contacts"].interrupt_broadcasts()
    await configure_command_menu(application)
    start_weekly_reviews(application)


async def stop_runtime(application: Application) -> None:
    await stop_weekly_reviews(application)
    await shutdown_broadcasts(application)


def build_application(settings: Settings) -> Application:
    application = (
        Application.builder()
        .token(settings.token)
        .post_init(initialize_runtime)
        .post_stop(stop_runtime)
        .build()
    )
    application.bot_data.update(
        contacts=ContactStore(settings.data_dir / "contacts.sqlite3"),
        settings=settings,
        xt_verifier=XTVerifier(settings),
    )
    # Record private users in an earlier group so normal routing still handles the update.
    application.add_handler(TypeHandler(Update, remember_user), group=-1)

    private = filters.ChatType.PRIVATE
    # Telegram uses the first matching handler in this group. Keep the fallbacks last.
    application.add_handlers([
        *(CommandHandler(name, handler, filters=private) for name, handler in PRIVATE_COMMANDS.items()),
        ChatJoinRequestHandler(reward_join_request),
        CallbackQueryHandler(broadcast_callback, pattern=r"^broadcast:"),
        CallbackQueryHandler(callback_handler),
        MessageHandler(private & filters.CONTACT, handle_contact),
        MessageHandler(filters.UpdateType.CHANNEL_POST & filters.TEXT, discover_channel_id),
        MessageHandler(private & filters.TEXT & ~filters.COMMAND, handle_messages),
        MessageHandler(private & filters.COMMAND, unknown_command),
    ])
    application.add_error_handler(handle_error)
    return application


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    configure_logging(settings)
    try:
        build_application(settings).run_polling(allowed_updates=[
            Update.MESSAGE, Update.CALLBACK_QUERY, Update.CHAT_JOIN_REQUEST, Update.CHANNEL_POST,
        ])
    except TelegramError as error:
        logging.getLogger(__name__).error("Telegram startup stopped (%s)", type(error).__name__)
        raise SystemExit("Check Telegram credentials, network access, and that only one instance is polling.") from None
