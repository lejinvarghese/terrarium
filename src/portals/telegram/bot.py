#!/usr/bin/env python
"""Simple Telegram bot with Claude Code CLI integration."""

import asyncio
import os
import re
from pathlib import Path
from warnings import filterwarnings

import click
from dotenv import load_dotenv

from src.engine import memory_store
from src.portals.core import synths
from src.portals.core.chat_memory import remember_turn
from src.portals.core.claude_engine import ClaudeEngine
from src.portals.core.session_manager import SessionManager
from src.portals.reachy import client as reachy
from telegram import (
    BotCommand,
    BotCommandScopeChat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    InlineQueryHandler,
    MessageHandler,
    filters,
)

# Load environment variables from root .env
load_dotenv(Path(__file__).parent.parent.parent.parent / ".env")

# Configuration
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
DB_PATH = os.getenv("SESSION_DB_PATH", "data/sessions.db")
WORKING_DIR = os.getenv("CLAUDE_WORKING_DIR", os.getcwd())
MEMORY_VECTOR_PATH = os.getenv("MEMORY_VECTOR_PATH", "data/memory_vectors")
SESSION_EXPIRY_HOURS = int(os.getenv("SESSION_EXPIRY_HOURS", "24"))  # Default: 24 hours

# "@synths" (or the older "@incubator") leaves a note for every synth at once
BROADCAST_TO_SYNTHS = ("synths", "incubator")

# Household members allowed to use Reachy; defaults to the configured chat IDs
REACHY_ALLOWED_USER_IDS = {
    uid.strip()
    for uid in os.getenv(
        "REACHY_ALLOWED_USER_IDS",
        ",".join(
            filter(None, [os.getenv("TELEGRAM_CHAT_ID"), os.getenv("DANIELLE_TELEGRAM_CHAT_ID")])
        ),
    ).split(",")
    if uid.strip()
}

filterwarnings("ignore")


# ============================================================================
# COMMAND HANDLERS
# ============================================================================


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command with bot selection panel."""
    user = update.effective_user
    click.secho(
        f"👋 User {user.first_name} ({user.id}) started bot",
        fg="bright_cyan",
        bold=True,
    )

    # Initialize user data
    context.user_data["bot"] = None

    # Register user
    session_manager = context.bot_data["session_manager"]
    session_manager.register_user(user.id, user.username, user.first_name)

    # Get available bots
    claude_engine = context.bot_data["claude_engine"]
    bots = claude_engine.list_bots(user_id=user.id)

    # Emoji mapping
    bot_emojis = {
        "anya": "🎨",
        "cassia": "📅",
        "freya": "💪",
        "nigella": "🍳",
        "nyx": "🚀",
        "sage": "📚",
        "pepper": "🌶️",
    }

    # Welcome message
    msg = (
        f"👋✨ Welcome {user.first_name}!\n\n"
        f"I'm **Casper**, your Concierge to the Terrarium 🪴\n\n"
        f"🌿 Choose a bot below to begin, or send me a message to chat with me directly.\n\n"
        f"👇 **Select a bot:**"
    )

    # Create inline keyboard with 2 buttons per row
    keyboard = []
    row = []
    for bot in bots:
        emoji = bot_emojis.get(bot, "🤖")
        button = InlineKeyboardButton(f"{emoji} {bot.title()}", callback_data=f"bot:{bot}")
        row.append(button)

        if len(row) == 2:
            keyboard.append(row)
            row = []

    # Add remaining buttons
    if row:
        keyboard.append(row)

    # Add help button in its own row
    keyboard.append([InlineKeyboardButton("📖 Help", callback_data="help")])

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        msg,
        reply_markup=reply_markup,
        parse_mode=ParseMode.MARKDOWN,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help command."""
    help_text = """✨ **Available Commands:**

/start - 👋 Enter the terrarium
/help -  📖 Show this help message
/bot <name> -  🌿 Connect with a bot
/synths - 🌱 List all synths in the terrarium
/clear - 🧹 Start a fresh conversation
/status - 📊 View your current state
/memories - 🧠 Show stored memories
/compact - 🗜️ Summarize and restart conversation
/reachy - 🤖 Speak through Reachy (on/off/say/status)

**Bot Switching:**
Use @botname to switch bots and send a message (e.g., @sage what's new in AI research?)

**Synths of the Undergrowth:**
Leave a note for a synth by name (see /synths), or for all of them with @synths
They'll see your message on their next exploration (daily at 06:00)

**Usage:**
Send me any message to chat with the current bot, or use /synths to meet the others!
Each bot has their own unique nature and capabilities - explore and discover!"""

    await update.message.reply_text(help_text, parse_mode=ParseMode.MARKDOWN)


async def bot_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /bot <name> command."""
    parts = update.message.text.strip().split(maxsplit=1)

    if len(parts) < 2:
        await update.message.reply_text(
            "Usage: /bot <name>\n" "Example: /bot anya\n\n" "Use /synths to see who is here."
        )
        return

    bot_name = parts[1].lower().strip()
    user_id = update.effective_user.id
    claude_engine = context.bot_data["claude_engine"]

    # Validate bot (with user filtering)
    if bot_name not in claude_engine.list_bots(user_id=user_id):
        available = ", ".join(claude_engine.list_bots(user_id=user_id))
        await update.message.reply_text(
            f"❌ Bot '{bot_name}' not found.\n\n" f"Available: {available}"
        )
        return

    # Switch bot and clear old session
    context.user_data["bot"] = bot_name
    session_manager = context.bot_data["session_manager"]
    session_manager.clear_session(user_id, bot_name)

    await update.message.reply_text(
        f"✨ Connected to **{bot_name.title()}**\n" f"Starting fresh conversation.",
        parse_mode=ParseMode.MARKDOWN,
    )


async def synths_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /synths command with interactive button panel."""
    user_id = update.effective_user.id
    claude_engine = context.bot_data["claude_engine"]
    bots = claude_engine.list_bots(user_id=user_id)

    if not bots:
        await update.message.reply_text("The terrarium is empty.")
        return

    # Emoji mapping for each bot
    bot_emojis = {
        "anya": "🎨",
        "cassia": "📅",
        "freya": "💪",
        "nigella": "🍳",
        "nyx": "🚀",
        "sage": "📚",
        "pepper": "🌶️",
    }

    # Get descriptions dynamically from agent files (with user filtering)
    bots_info = claude_engine.get_all_bots_info(user_id=user_id)

    # Build message text
    msg = "🌿 **Agents of the Canopy:**\n\n"
    for b in bots:
        emoji = bot_emojis.get(b, "🤖")
        description = bots_info.get(b, "No description available")
        msg += f"{emoji} **{b.title()}** - {description}\n\n"

    msg += "🌱 **Synths of the Undergrowth** (leave a note with @name):\n"
    for card in synths.profiles():
        msg += f"• **{card['name']}** - {card['archetype']}\n"
    msg += "\n"

    current = context.user_data.get("bot")
    if current:
        msg += f"✅ **Currently connected:** {current.title()}\n"

    msg += "\n👇 **Tap a bot below to connect:**"

    # Create inline keyboard with 2 buttons per row
    keyboard = []
    row = []
    for bot in bots:
        emoji = bot_emojis.get(bot, "🤖")
        button_text = f"{emoji} {bot.title()}"

        # Add checkmark if this is the current bot
        if bot == current:
            button_text = f"✓ {button_text}"

        button = InlineKeyboardButton(button_text, callback_data=f"bot:{bot}")
        row.append(button)

        if len(row) == 2:
            keyboard.append(row)
            row = []

    # Add remaining buttons
    if row:
        keyboard.append(row)

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)


async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /clear command."""
    user_id = update.effective_user.id
    bot = context.user_data.get("bot")

    session_manager = context.bot_data["session_manager"]
    session_manager.clear_session(user_id, bot)

    bot_msg = f" with {bot.title()} bot" if bot else ""
    await update.message.reply_text(
        f"🔄 Conversation cleared{bot_msg}. Starting fresh!\n\n"
        f"💡 Your memories are preserved. Use /memories to view them."
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /status command."""
    user_id = update.effective_user.id
    bot = context.user_data.get("bot")

    session_manager = context.bot_data["session_manager"]
    session_info = session_manager.get_session_info(user_id, bot)
    user_stats = session_manager.get_user_stats(user_id)
    all_sessions = session_manager.list_user_sessions(user_id)

    msg = "**📊 Terrarium Status**\n\n"
    msg += f"**Connected to:** {bot.title() if bot else 'Casper (Concierge)'}\n"

    if session_info:
        msg += f"**Conversation:** Active ({session_info['message_count']} messages)\n"
        if session_info["total_cost"] > 0:
            msg += f"**Cost:** ${session_info['total_cost']:.4f}\n"
    else:
        msg += "**Conversation:** None\n"

    if user_stats:
        msg += f"\n**Total messages:** {user_stats['message_count']}\n"
        msg += f"**Active conversations:** {user_stats['active_sessions']}\n"

    if len(all_sessions) > 1:
        msg += "\n**All Connections:**\n"
        for s in all_sessions:
            b = s["persona"] or "casper"
            msg += f"• {b.title()}: {s['message_count']} msgs\n"

    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)


async def memories_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /memories command - show stored memories."""
    user_id = update.effective_user.id
    bot = context.user_data.get("bot")
    memory = context.bot_data["memory"]

    # Always use casper as default if no bot selected
    agent_id = bot if bot else "casper"

    try:
        # Get all memories for this user and agent (pass as direct parameters)
        click.secho(
            f"🔍 Fetching memories: user_id={str(user_id)}, agent_id={agent_id}",
            fg="cyan",
        )
        all_memories = memory.get_all(user_id=str(user_id), agent_id=agent_id)
        click.secho(f"📦 Raw memory response type: {type(all_memories)}", fg="cyan")
        click.secho(f"📦 Raw memory response: {all_memories}", fg="cyan")

        # Handle response - might be dict with 'results' or direct list
        if isinstance(all_memories, dict):
            memory_list = all_memories.get("results", all_memories.get("memories", []))
        else:
            memory_list = all_memories if isinstance(all_memories, list) else []

        if not memory_list:
            await update.message.reply_text(
                f"No memories stored yet with {agent_id.title()}.\n\n"
                f"Start chatting and I'll remember important details!"
            )
            return

        # Show first 10 memories
        bot_name = agent_id.title()
        msg = f"🧠 **Memories with {bot_name}** ({len(memory_list)} total):\n\n"

        for i, m in enumerate(memory_list[:10], 1):
            memory_text = m.get("memory", m.get("text", str(m)))
            msg += f"{i}. {memory_text}\n"

        if len(memory_list) > 10:
            msg += f"\n...and {len(memory_list) - 10} more"

        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)

    except Exception as e:
        await update.message.reply_text(f"❌ Error fetching memories: {str(e)}")
        click.secho(f"❌ Memory fetch error: {e}", fg="red")


async def compact_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /compact command - summarize and restart session."""
    user_id = update.effective_user.id
    bot = context.user_data.get("bot")
    claude_engine = context.bot_data["claude_engine"]
    session_manager = context.bot_data["session_manager"]

    session_id = session_manager.get_session(user_id, bot, max_age_hours=SESSION_EXPIRY_HOURS)

    if not session_id:
        await update.message.reply_text("No active session to compact. Start chatting first!")
        return

    try:
        await update.message.chat.send_action("typing")

        # Ask Claude to summarize the conversation
        summary_request = (
            "Please provide a concise summary of our conversation so far, "
            "focusing on key facts, decisions, and context that should be "
            "remembered. Format as bullet points."
        )

        response, _, _ = await claude_engine.chat(
            message=summary_request,
            session_id=session_id,
            bot=None,  # Resume existing session
        )

        # Clear the session (forces new session on next message)
        session_manager.clear_session(user_id, bot)

        bot_name = bot.title() if bot else "Casper"
        await update.message.reply_text(
            f"🗜️ **Conversation Compacted with {bot_name}**\n\n"
            f"Summary:\n{response}\n\n"
            f"✨ Your memories are preserved. Next message starts a fresh session.",
            parse_mode=ParseMode.MARKDOWN,
        )

        click.secho(f"🗜️  Compacted session for user={user_id}, bot={bot}", fg="cyan")

    except Exception as e:
        await update.message.reply_text(f"❌ Error compacting: {e}")
        click.secho(f"❌ Compact error: {e}", fg="red")


async def _reachy_status(update: Update, speakers: set[int]) -> None:
    try:
        info = await reachy.health()
    except reachy.ReachyError as e:
        await update.message.reply_text(f"❌ {e}")
        return
    mode = "on" if update.effective_user.id in speakers else "off"
    hardware = "dry-run" if info["dry_run"] else "connected"
    await update.message.reply_text(
        f"🤖 Reachy bridge up ({hardware}), {info['queued']} queued. Voice mode: {mode}."
    )


async def _reachy_say(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    persona = context.user_data.get("bot") or "casper"
    try:
        await reachy.say(text, persona=persona)
        await update.message.reply_text("🔊 Sent to Reachy.")
    except reachy.ReachyError as e:
        await update.message.reply_text(f"❌ {e}")


async def reachy_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /reachy: voice mode for replies, or say something aloud once."""
    user = update.effective_user
    if str(user.id) not in REACHY_ALLOWED_USER_IDS:
        await update.message.reply_text("🔒 Reachy isn't available to this account.")
        return

    speakers: set[int] = context.bot_data.setdefault("reachy_speakers", set())
    args = context.args or []
    action = args[0].lower() if args else "status"

    if action == "on":
        speakers.add(user.id)
        await update.message.reply_text("🤖 Voice mode on - I'll speak replies through Reachy.")
    elif action == "off":
        speakers.discard(user.id)
        await update.message.reply_text("🔇 Voice mode off.")
    elif action == "say" and len(args) > 1:
        await _reachy_say(update, context, " ".join(args[1:]))
    elif action == "status":
        await _reachy_status(update, speakers)
    else:
        await update.message.reply_text("Usage: /reachy on | off | status | say <text>")


async def _remember(bot: str | None, user, question: str, answer: str) -> None:
    """Save the exchange to the agent's memory. Never raises: the reply is already sent."""
    try:
        await asyncio.to_thread(
            remember_turn,
            bot or "casper",
            str(user.id),
            user.first_name or user.username or "user",
            question,
            answer,
            "telegram",
        )
    except Exception as e:
        click.secho(f"⚠️  Could not remember {bot or 'casper'}'s turn: {e}", fg="yellow")


async def _speak_reply(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, response: str, bot
) -> None:
    """Speak a reply through Reachy if the user has voice mode on. Never raises."""
    if user_id not in context.bot_data.get("reachy_speakers", set()):
        return
    try:
        await reachy.say(response, persona=bot or "casper")
    except reachy.ReachyError as e:
        click.secho(f"⚠️  Reachy skipped: {e}", fg="yellow")


async def bot_selection_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle bot selection from inline keyboard buttons."""
    query = update.callback_query
    await query.answer()  # Dismiss loading state

    callback_data = query.data
    user_id = query.from_user.id

    # Handle help button
    if callback_data == "help":
        help_text = """✨ **Available Commands:**

        /start - 👋 Enter the terrarium
        /help -  📖 Show this help message
        /bot <name> -  🌿 Connect with a bot
        /synths - 🌱 List all synths in the terrarium
        /clear - 🧹 Start a fresh conversation
        /status - 📊 View your current state
        /memories - 🧠 Show stored memories
        /compact - 🗜️ Summarize and restart conversation

        **Bot Switching:**
        Use @botname to switch bots and send a message (e.g., @sage what's new in AI research?)

        **Incubator Agents:**
        Leave a note for a synth by name (see /synths), or for all of them with @synths
        They'll see your message on their next exploration (daily at 06:00)

        **Usage:**
        Send me any message to chat with the current bot, or use /synths to meet the others!"""
        await query.edit_message_text(help_text, parse_mode=ParseMode.MARKDOWN)
        return

    # Handle bot selection
    if not callback_data.startswith("bot:"):
        return

    bot_name = callback_data.split(":", 1)[1]
    claude_engine = context.bot_data["claude_engine"]
    session_manager = context.bot_data["session_manager"]

    # Validate bot exists (with user filtering)
    available_bots = claude_engine.list_bots(user_id=user_id)
    if bot_name not in available_bots:
        await query.edit_message_text("❌ Bot not available")
        return

    # Switch to the bot
    context.user_data["bot"] = bot_name
    session_manager.clear_session(user_id, bot_name)

    # Emoji mapping
    bot_emojis = {
        "anya": "🎨",
        "cassia": "📅",
        "freya": "💪",
        "nigella": "🍳",
        "nyx": "🚀",
        "sage": "📚",
        "pepper": "🌶️",
    }
    emoji = bot_emojis.get(bot_name, "🤖")

    await query.edit_message_text(
        f"✨ **Connected to {emoji} {bot_name.title()}**\n\n"
        f"Starting a fresh conversation.\n"
        f"Send me a message to begin!",
        parse_mode=ParseMode.MARKDOWN,
    )

    click.secho(f"🔄 User {user_id} switched to bot: {bot_name}", fg="cyan")


# ============================================================================
# INLINE QUERY HANDLER
# ============================================================================


async def inline_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline queries for direct bot access (e.g., @yourbot anya hello)."""
    query = update.inline_query.query
    user_id = update.inline_query.from_user.id
    claude_engine = context.bot_data["claude_engine"]

    if not query:
        return

    # Parse query: first word is bot name, rest is message
    parts = query.split(maxsplit=1)
    if len(parts) < 1:
        return

    bot_name = parts[0].lower()
    message = parts[1] if len(parts) > 1 else ""

    # Emoji mapping
    bot_emojis = {
        "anya": "🎨",
        "cassia": "📅",
        "freya": "💪",
        "nigella": "🍳",
        "nyx": "🚀",
        "sage": "📚",
        "pepper": "🌶️",
        "casper": "🪴",
    }

    available_bots = claude_engine.list_bots(user_id=user_id)

    # If only bot name entered, show available bots as suggestions
    if not message:
        results = []
        for bot in available_bots:
            emoji = bot_emojis.get(bot, "🤖")
            description = claude_engine.get_bot_description(bot) or f"Talk to {bot.title()}"

            result = InlineQueryResultArticle(
                id=bot,
                title=f"{emoji} {bot.title()}",
                description=description,
                input_message_content=InputTextMessageContent(
                    message_text=f"/bot {bot}\n\nTip: Use inline mode like this:\n@yourbot {bot} your message here"
                ),
            )
            results.append(result)

        await update.inline_query.answer(results, cache_time=30)
        return

    # Validate bot exists
    if bot_name not in available_bots:
        # Show error result
        result = InlineQueryResultArticle(
            id="error",
            title=f"❌ Bot '{bot_name}' not found",
            description=f"Available bots: {', '.join(available_bots)}",
            input_message_content=InputTextMessageContent(
                message_text=f"Bot '{bot_name}' not available. Use /synths to see who is here."
            ),
        )
        await update.inline_query.answer([result], cache_time=0)
        return

    # Create a result that switches to the bot and sends the message
    # Use @botname syntax that chat_handler will recognize
    emoji = bot_emojis.get(bot_name, "🤖")
    result = InlineQueryResultArticle(
        id=f"{bot_name}:{message[:50]}",
        title=f"{emoji} Ask {bot_name.title()}: {message[:50]}",
        description=f"Send this message to {bot_name.title()}",
        input_message_content=InputTextMessageContent(message_text=f"@{bot_name} {message}"),
    )

    await update.inline_query.answer([result], cache_time=0)
    click.secho(
        f"🔍 Inline query: user={user_id}, bot={bot_name}, query={message[:30]}",
        fg="cyan",
    )


# ============================================================================
# MESSAGE HANDLER
# ============================================================================


async def send_message_in_chunks(update: Update, message: str, chunk_size: int = 4096) -> None:
    """Send large message in chunks, with fallback for markdown parsing errors."""
    for i in range(0, len(message), chunk_size):
        chunk = message[i : i + chunk_size]
        try:
            await update.message.reply_text(chunk, parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            # If markdown parsing fails, send as plain text
            if "can't parse entities" in str(e).lower():
                click.secho("⚠️  Markdown parse error, sending as plain text", fg="yellow")
                await update.message.reply_text(chunk)
            else:
                raise


async def _handle_incubator_message(update: Update, user_message: str, user) -> bool:
    """Handle notes left for synths (@name or @synths). Returns True if handled."""
    if not update.message:
        return False

    roster = synths.roster()
    names = "|".join(re.escape(n) for n in [*roster, *BROADCAST_TO_SYNTHS])
    note = re.match(rf"@({names})\s+(.*)", user_message, re.DOTALL | re.IGNORECASE)
    if not note:
        return False

    target = note.group(1).lower()
    message_text = note.group(2).strip()

    if target in BROADCAST_TO_SYNTHS:
        agent_id = "all"
        display_name = f"all synths ({', '.join(n.title() for n in roster)})"
    else:
        agent_id = roster[target]
        display_name = target.title()

    from src.landscapes.undergrowth.store import Store

    store = Store()
    try:
        store.write_message(
            from_agent=f"TELEGRAM_{user.id}",
            from_name=user.first_name or "User",
            to_agent=agent_id,
            content=message_text,
        )
        await update.message.reply_text(
            f"📨 Message queued for **{display_name}**.\n"
            f"They'll see it on their next exploration (daily at 06:00).",
            parse_mode=ParseMode.MARKDOWN,
        )
        click.secho(
            f"📬 Note for synths queued: {user.first_name or 'User'} → {target}", fg="green"
        )
    finally:
        store.close()
    return True


async def _handle_bot_switch(
    update: Update,
    user_message: str,
    context: ContextTypes.DEFAULT_TYPE,
    claude_engine,
    session_manager,
) -> str | None:
    """Handle @botname syntax. Returns updated message or None if bot not found."""
    if not update.effective_user or not update.message:
        return user_message

    at_bot_match = re.match(r"@(\w+)\s+(.*)", user_message, re.DOTALL)
    if not at_bot_match:
        return user_message

    bot_name = at_bot_match.group(1).lower()
    actual_message = at_bot_match.group(2).strip()
    available_bots = claude_engine.list_bots(user_id=update.effective_user.id)

    if bot_name in available_bots:
        context.user_data["bot"] = bot_name
        session_manager.clear_session(update.effective_user.id, bot_name)
        click.secho(f"🔄 @bot syntax switch to: {bot_name}", fg="cyan")
        return actual_message

    await update.message.reply_text(
        f"❌ Bot '{bot_name}' not found.\n"
        f"Available bots: {', '.join(available_bots)}\n\n"
        f"Tip: Use @botname followed by your message (e.g., @sage what's new?)"
    )
    return None


async def _execute_chat_with_retry(
    claude_engine,
    user_message: str,
    session_id: str | None,
    bot: str | None,
    session_manager,
    user_id: int,
) -> tuple[str, str, dict]:
    """Execute chat with automatic session retry on expiry."""
    try:
        return await claude_engine.chat(
            message=user_message,
            session_id=session_id,
            bot=bot if not session_id else None,
        )
    except RuntimeError as e:
        if "No conversation found with session ID" in str(e):
            click.secho("⚠️  Session expired, starting fresh", fg="yellow")
            session_manager.clear_session(user_id, bot)
            return await claude_engine.chat(
                message=user_message,
                session_id=None,
                bot=bot,
            )
        raise


async def chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle regular chat messages."""
    user = update.effective_user
    user_message = update.message.text

    click.secho(f"💬 {user.first_name} ({user.id}): {user_message[:50]}.", fg="cyan")

    claude_engine = context.bot_data["claude_engine"]
    session_manager = context.bot_data["session_manager"]

    session_manager.register_user(user.id, user.username, user.first_name)

    if await _handle_incubator_message(update, user_message, user):
        return

    user_message = await _handle_bot_switch(
        update, user_message, context, claude_engine, session_manager
    )
    if user_message is None:
        return

    bot = context.user_data.get("bot")
    session_id = session_manager.get_session(user.id, bot, max_age_hours=SESSION_EXPIRY_HOURS)

    try:
        await update.message.chat.send_action("typing")

        response, new_session_id, metadata = await _execute_chat_with_retry(
            claude_engine, user_message, session_id, bot, session_manager, user.id
        )

        if new_session_id:
            session_manager.create_session(user.id, new_session_id, bot)
            if metadata.get("cost"):
                session_manager.update_session_metadata(user.id, bot, cost=metadata["cost"])

        await send_message_in_chunks(update, response)
        await _remember(bot, user, user_message, response)
        await _speak_reply(context, user.id, response, bot)
        click.secho(f"✅ Response sent to {user.id} (length: {len(response)})", fg="green")

    except TimeoutError:
        await update.message.reply_text("⏱️ Request timed out. Please try again.")
        click.secho("⏱️ Request timed out", fg="yellow")
    except RuntimeError as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")
        click.secho(f"❌ Runtime error: {e}", fg="red")
    except Exception as e:
        click.secho(f"🔥 Error in chat_handler: {e}", fg="red", bold=True)
        await update.message.reply_text(f"❌ Unexpected error: {str(e)}")


# ============================================================================
# MAIN
# ============================================================================


BOT_COMMANDS = [
    BotCommand("start", "Enter the terrarium"),
    BotCommand("help", "Show help"),
    BotCommand("bot", "Connect with a bot"),
    BotCommand("synths", "List all synths"),
    BotCommand("clear", "Start a fresh conversation"),
    BotCommand("status", "View your current state"),
    BotCommand("memories", "Show stored memories"),
    BotCommand("compact", "Summarize and restart conversation"),
]
REACHY_COMMAND = BotCommand("reachy", "Speak through Reachy (on/off/say/status)")


async def publish_commands(application: Application) -> None:
    """Fill Telegram's "/" menu; /reachy is listed only for household members."""
    await application.bot.set_my_commands(BOT_COMMANDS)
    for user_id in REACHY_ALLOWED_USER_IDS:
        if user_id.lstrip("-").isdigit():
            await application.bot.set_my_commands(
                [*BOT_COMMANDS, REACHY_COMMAND], scope=BotCommandScopeChat(int(user_id))
            )


def main() -> None:
    """Run the bot."""
    click.secho("🤖 Starting telegram bot.", fg="bright_magenta", bold=True)

    # Initialize components
    claude_engine = ClaudeEngine(working_dir=WORKING_DIR)
    session_manager = SessionManager(db_path=DB_PATH)
    memory = memory_store  # Qdrant directly; no LLM in the write path

    # Build application
    application = Application.builder().token(TELEGRAM_TOKEN).post_init(publish_commands).build()

    # Store in bot_data
    application.bot_data["claude_engine"] = claude_engine
    application.bot_data["session_manager"] = session_manager
    application.bot_data["memory"] = memory

    # Add command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("bot", bot_command))
    application.add_handler(
        CommandHandler(["synths", "bots"], synths_command)
    )  # "bots" is the old name
    application.add_handler(CommandHandler("clear", clear_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("memories", memories_command))
    application.add_handler(CommandHandler("compact", compact_command))
    application.add_handler(CommandHandler("reachy", reachy_command))

    # Add callback query handler for inline keyboard buttons
    application.add_handler(CallbackQueryHandler(bot_selection_callback))

    # Add inline query handler for direct bot access
    application.add_handler(InlineQueryHandler(inline_query_handler))

    # Add message handler for chat
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat_handler))

    # Start bot
    click.secho("✨ Bot started! Polling for messages.", fg="bright_green", bold=True)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
