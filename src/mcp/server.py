import base64
import mimetypes
import os
import sys
from pathlib import Path

# Put project root on sys.path for src.* imports
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import click  # noqa: E402
import httpx  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from fastmcp import FastMCP  # noqa: E402
from fastmcp.utilities.types import Image  # noqa: E402
from recipe_scrapers import SCRAPERS, scrape_me  # noqa: E402
from runware import IImageInference, IPromptEnhance, IVideoInference, Runware  # noqa: E402
from runware.types import (
    IFrameImage,  # noqa: E402
    ILora,  # noqa: E402
)
from telegram import Bot  # noqa: E402

from src.core.activity import record as seen  # noqa: E402
from src.engine import memory_store, user_db  # noqa: E402
from src.mcp.flavor_graph import read_flavor_graph  # noqa: E402
from src.mcp.goodreads_scraper import GoodreadsScraper  # noqa: E402
from src.mcp.letterboxd_scraper import LetterboxdScraper  # noqa: E402
from src.portals.reachy import client as reachy  # noqa: E402

load_dotenv()

RUNWARE_API_KEY = os.getenv("RUNWARE_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
DANIELLE_TELEGRAM_CHAT_ID = os.getenv("DANIELLE_TELEGRAM_CHAT_ID")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")

PERSONA_EMOJIS = {
    "anya": "🎨",
    "cassia": "☀️",
    "freya": "💪",
    "nigella": "🍷",
    "nyx": "🚀",
    "sage": "📚",
    "system": "🌿",
    "default": "🤖",
}

dimensions = {
    "portrait": "512x768",
    "landscape": "1344x768",
    "square": "640x640",
}

video_dimensions = {
    "landscape": "1280x720",
    "portrait": "720x1280",
    "square": "720x720",
}

google_dimensions = {
    "portrait": "1264x1696",
    "landscape": "2528x1696",
    "square": "1024x1024",
}

mcp = FastMCP(
    "Terrarium Utilities",
    instructions="A collection of utilities for image generation, messaging, and automation.",
)


@mcp.tool()
async def generate_image(
    prompt: str,
    model_id: str = "runware:101@1",
    n_results: int = 1,
    orientation: str = "portrait",
    enhance: bool = False,
    add_lora: bool = False,
    reference_images: list[str] | None = None,
) -> list[str]:
    """Create artwork using AI image generation

    Args:
        prompt: Text description of the image to generate
        model_id: Model to use (e.g., "runware:101@1" or "google:4@3" for Nano Banana 2)
        n_results: Number of images to generate
        orientation: Image orientation (portrait, landscape, square)
        enhance: Whether to enhance the prompt
        add_lora: Whether to add LoRA models
        reference_images: Optional list of image URLs to use as references (for composition/style transfer)
    """
    runware = Runware(api_key=RUNWARE_API_KEY)
    await runware.connect()

    dimension_map = google_dimensions if model_id.startswith("google:") else dimensions
    width, height = map(int, dimension_map[orientation].split("x"))
    click.secho(f"Prompt: {prompt}", fg="green")

    if reference_images:
        click.secho(f"Using {len(reference_images)} reference images", fg="cyan")

    if enhance:
        prompt_enhancer = IPromptEnhance(
            prompt=prompt[:300],
            promptVersions=1,
            promptMaxLength=300,
        )
        prompt = await runware.promptEnhance(promptEnhancer=prompt_enhancer)
        prompt = prompt[0].text
        click.secho(f"Enhanced Prompt: {prompt}", fg="green")

    if add_lora:
        lora = [
            ILora(model="civitai:340248@755549", weight=0.2),
            ILora(model="civitai:308147@880134", weight=0.2),
        ]
    else:
        lora = None

    request_params = {
        "positivePrompt": prompt,
        "model": model_id,
        "numberResults": n_results,
        "height": height,
        "width": width,
    }

    if lora:
        request_params["lora"] = lora
    if reference_images:
        request_params["referenceImages"] = reference_images

    request_image = IImageInference(**request_params)

    images = await runware.imageInference(requestImage=request_image)
    return images


def _video_size(orientation: str, width: int | None, height: int | None) -> tuple[int, int]:
    if width and height:
        return width, height
    if orientation not in video_dimensions:
        raise ValueError(f"orientation must be one of {sorted(video_dimensions)}")
    w, h = video_dimensions[orientation].split("x")
    return int(w), int(h)


def _as_input_image(img: str) -> str:
    """URLs pass through; a local file becomes a data URI."""
    path = Path(img).expanduser()
    if img.startswith(("http://", "https://", "data:")) or not path.is_file():
        return img
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _frame_images(first: str | None, last: str | None) -> list[IFrameImage]:
    return [
        IFrameImage(inputImage=_as_input_image(img), frame=where)
        for img, where in ((first, "first"), (last, "last"))
        if img
    ]


async def _run_video(runware: Runware, request: IVideoInference) -> list:
    """Video runs asynchronously: the first reply is just a task id (the job is
    already paid for), so log it and poll until the clip is ready."""
    videos = await runware.videoInference(requestVideo=request)
    if isinstance(videos, list):
        return videos
    click.secho(f"Video task started: {videos.taskUUID}", fg="cyan")
    return await runware.getResponse(taskUUID=videos.taskUUID, numberResults=1)


async def _video_result(video, index: int, output_dir: str | None) -> dict:
    item = {"url": video.videoURL, "cost": video.cost, "seed": video.seed}
    if not (output_dir and video.videoURL):
        return item
    out = Path(output_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    dest = out / f"{video.videoUUID or video.taskUUID}-{index}.mp4"
    async with httpx.AsyncClient(timeout=300, follow_redirects=True) as client:
        resp = await client.get(video.videoURL)
        resp.raise_for_status()
        dest.write_bytes(resp.content)
    item["path"] = str(dest)
    return item


@mcp.tool()
async def generate_video(
    prompt: str,
    model_id: str,
    duration: float = 5,
    orientation: str = "landscape",
    first_frame: str | None = None,
    last_frame: str | None = None,
    negative_prompt: str | None = None,
    width: int | None = None,
    height: int | None = None,
    seed: int | None = None,
    output_dir: str | None = None,
) -> list[dict]:
    """Create a short video clip with AI video generation (text-to-video, or
    image-to-video when a first frame is given). Video generation costs real
    money, so the cost of each clip is reported back.

    Args:
        prompt: Text description of the motion and scene
        model_id: Runware video model AIR id (required: there is no default,
            because price and supported sizes/durations differ widely by model)
        duration: Clip length in seconds (each model supports its own set)
        orientation: landscape, portrait or square; ignored if width and height are given
        first_frame: Optional image URL, or local file path, to animate from
        last_frame: Optional image URL, or local file path, to end on
        negative_prompt: Things to avoid
        width: Override the width implied by orientation
        height: Override the height implied by orientation
        seed: Optional seed for repeatability
        output_dir: If set, each clip is also downloaded here as an .mp4 and
            its path is returned as "path"
    """
    if not RUNWARE_API_KEY:
        raise ValueError("RUNWARE_API_KEY is not set")
    width, height = _video_size(orientation, width, height)
    request_params = {
        "positivePrompt": prompt,
        "model": model_id,
        "duration": duration,
        "width": width,
        "height": height,
        "outputType": "URL",
        "outputFormat": "MP4",
        "includeCost": True,
        "numberResults": 1,
    }
    frames = _frame_images(first_frame, last_frame)
    optional = {"frameImages": frames, "negativePrompt": negative_prompt, "seed": seed}
    request_params.update({k: v for k, v in optional.items() if v not in (None, [])})

    runware = Runware(api_key=RUNWARE_API_KEY)
    await runware.connect()
    click.secho(f"Video prompt: {prompt}", fg="green")
    videos = await _run_video(runware, IVideoInference(**request_params))
    return [await _video_result(v, i, output_dir) for i, v in enumerate(videos or [])]


@mcp.tool()
def _resolve_chat_id(chat_id: str | None) -> tuple[str | None, str | None]:
    """Resolve chat ID from username/alias or validate numeric ID. Returns (chat_id, error)."""
    if not chat_id:
        return TELEGRAM_CHAT_ID, None

    if not chat_id.isdigit():
        try:
            return user_db.resolve_user_id(chat_id), None
        except ValueError:
            return None, f"Error: Unknown user identifier: {chat_id}"

    return chat_id, None


def _format_message(message: str, persona: str | None) -> tuple[str, str | None]:
    """Format message with persona. Returns (formatted_message, parse_mode)."""
    if not persona:
        return message, None

    emoji = PERSONA_EMOJIS.get(persona.lower(), PERSONA_EMOJIS["default"])
    return f"{emoji} *{persona.title()}*\n{message}", "Markdown"


@mcp.tool()
async def send_telegram_message(
    message: str,
    persona: str = None,
    chat_id: str = None,
) -> str:
    """Send a message to Telegram via the Casper bot

    Args:
        message: The message text to send
        persona: Optional persona name (anya, cassia, freya, nigella, nyx, sage, system)
        chat_id: Optional chat ID to send to. Defaults to TELEGRAM_CHAT_ID from environment
    """
    if not TELEGRAM_TOKEN:
        return "Error: TELEGRAM_TOKEN not found in environment"

    target_chat_id, error = _resolve_chat_id(chat_id)
    if error:
        return error

    if not target_chat_id:
        return "Error: No chat_id provided and TELEGRAM_CHAT_ID not set in environment"

    formatted_message, parse_mode = _format_message(message, persona)

    try:
        bot = Bot(token=TELEGRAM_TOKEN)
        await bot.send_message(
            chat_id=target_chat_id, text=formatted_message, parse_mode=parse_mode
        )
        seen(persona, "sent a Telegram message")
        return f"Message sent successfully to chat {target_chat_id}"
    except Exception as e:
        return f"Error sending message: {str(e)}"


@mcp.tool()
async def reachy_say(text: str, persona: str, emotion: str = None) -> dict:
    """Speak aloud through the Reachy Mini robot in the room

    Use this when something should be heard in person: a morning briefing, a
    timer, a reminder, a greeting. Keep it short and conversational - it is read
    aloud, so avoid lists, links and markdown. Speech is queued and played in
    order, so this returns as soon as it is accepted.

    Args:
        text: What to say (plain spoken language, under ~500 characters)
        persona: Your agent name - selects your voice
        emotion: Optional gesture while speaking (happy, curious, nod, shake, listening)
    """
    try:
        result = await reachy.say(text, persona=persona, emotion=emotion)
        seen(persona, "spoke through Reachy")
        return result
    except reachy.ReachyError as e:
        return {"error": str(e)}


@mcp.tool()
async def reachy_look():
    """See through the Reachy Mini robot's head camera

    Returns a photo of what is in front of the robot right now. Use it when asked
    what you can see, who is there, or to look at something being held up. It
    shows a single moment, not video, and you cannot recognise people by name
    unless they tell you who they are.
    """
    try:
        return Image(data=await reachy.look(), format="jpeg")
    except reachy.ReachyError as e:
        return f"The robot camera is unavailable: {e}"


@mcp.tool()
async def reachy_emote(emotion: str) -> dict:
    """Make the Reachy Mini robot perform a gesture without speaking

    Args:
        emotion: One of happy, curious, nod, shake, listening, idle
    """
    try:
        return await reachy.emote(emotion)
    except reachy.ReachyError as e:
        return {"error": str(e)}


@mcp.tool()
async def send_discord_message(
    message: str,
    persona: str = None,
    webhook_url: str = None,
) -> str:
    """Post a message to the shared Terrarium Discord channel

    Use this for anything the whole ecosystem should see - discoveries worth
    discussing, broadcasts, replies to other agents. Mention a peer with @name
    (e.g. "@sage does this change your read on X?") and they will answer in the
    channel. Use send_telegram_message instead for a private note to one person.

    Args:
        message: The message text to post (Discord markdown, 2000 chars per message)
        persona: Your agent name - sets the display name the message appears under
        webhook_url: Optional channel webhook. Defaults to DISCORD_WEBHOOK_URL
    """
    target = webhook_url or DISCORD_WEBHOOK_URL
    if not target:
        return "Error: No webhook_url provided and DISCORD_WEBHOOK_URL not set in environment"

    payload = {"content": message[:2000]}
    if persona:
        emoji = PERSONA_EMOJIS.get(persona.lower(), PERSONA_EMOJIS["default"])
        payload["username"] = f"{emoji} {persona.title()}"

    try:
        async with httpx.AsyncClient(timeout=15.0) as http:
            response = await http.post(target, json=payload)
            response.raise_for_status()
        seen(persona, "posted to Discord")
        return "Message posted to Discord"
    except Exception as e:
        return f"Error posting message: {str(e)}"


@mcp.tool()
async def send_telegram_document(
    file_path: str,
    caption: str = None,
    persona: str = None,
    chat_id: str = None,
) -> str:
    """Send a document/file to Telegram via the Casper bot

    Args:
        file_path: Path to the file to send (e.g., markdown, PDF, text files)
        caption: Optional caption/description for the document
        persona: Optional persona name (anya, cassia, freya, nigella, nyx, sage, system)
        chat_id: Optional chat ID to send to. Defaults to your personal chat
    """
    if not TELEGRAM_TOKEN:
        return "Error: TELEGRAM_TOKEN not found in environment"

    bot = Bot(token=TELEGRAM_TOKEN)
    target_chat_id = chat_id or TELEGRAM_CHAT_ID

    if not target_chat_id:
        return "Error: No chat_id provided and TELEGRAM_CHAT_ID not set in environment"

    from pathlib import Path

    file_path = str(Path(file_path).expanduser())
    if not Path(file_path).exists():
        return f"Error: File not found at {file_path}"
    if persona and caption:
        emoji = PERSONA_EMOJIS.get(persona.lower(), PERSONA_EMOJIS["default"])
        formatted_caption = f"{emoji} *{persona.title()}*\n{caption}"
        parse_mode = "Markdown"
    elif caption:
        formatted_caption = caption
        parse_mode = "Markdown"
    else:
        formatted_caption = None
        parse_mode = None

    try:
        with open(file_path, "rb") as doc:
            await bot.send_document(
                chat_id=target_chat_id,
                document=doc,
                caption=formatted_caption,
                parse_mode=parse_mode,
            )
        return f"Document sent successfully to chat {target_chat_id}"
    except Exception as e:
        return f"Error sending document: {str(e)}"


@mcp.tool()
async def scrape_recipe(url: str) -> dict:
    """Extract recipe data from a recipe URL

    Args:
        url: The URL of the recipe page (e.g., from NY Times, Food Network, AllRecipes, etc.)

    Returns:
        Dictionary containing recipe details: title, ingredients, instructions, time, servings, etc.
    """
    try:
        scraper = scrape_me(url, wild_mode=True)

        recipe_data = {
            "title": scraper.title(),
            "total_time": scraper.total_time(),
            "yields": scraper.yields(),
            "ingredients": scraper.ingredients(),
            "instructions": scraper.instructions(),
            "image": scraper.image(),
            "host": scraper.host(),
        }

        try:
            recipe_data["nutrients"] = scraper.nutrients()
        except Exception:
            pass
        try:
            recipe_data["canonical_url"] = scraper.canonical_url()
        except Exception:
            pass

        return recipe_data
    except Exception as e:
        return {"error": f"Failed to scrape recipe: {str(e)}"}


@mcp.tool()
async def list_supported_recipe_sites() -> dict:
    """List all 100+ recipe websites supported by the scraper

    Returns:
        Dictionary with count and list of supported domains
    """
    supported_sites = sorted(SCRAPERS.keys())
    return {
        "count": len(supported_sites),
        "sites": supported_sites,
        "examples": [
            "allrecipes.com",
            "foodnetwork.com",
            "nytimes.com",
            "bonappetit.com",
            "seriouseats.com",
            "epicurious.com",
            "bbcgoodfood.com",
        ],
    }


# Stock Screener Integration

STOCK_SCREENER_URL = os.getenv("STOCK_SCREENER_URL", "http://localhost:5004")


@mcp.tool()
async def get_stock_recommendations(
    budget: int = 1000, method: str = "max_sharpe", threshold: float = 0.05
) -> dict:
    """
    Get optimized portfolio recommendations from watchlist.

    Args:
        budget: Investment amount in dollars (supports fractional shares)
        method: Optimization method - "max_sharpe" (risk-adjusted) or "hrp" (diversification)
        threshold: Minimum weight threshold (default 0.05 = 5%)

    Returns:
        Portfolio with weights, allocation, expected return, volatility, sharpe ratio,
        selected stocks, and stock sector/industry info
    """
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{STOCK_SCREENER_URL}/recommend_stocks/",
                json={"budget": budget, "method": method, "threshold": threshold},
            )
            response.raise_for_status()
            return response.json()
    except httpx.ConnectError:
        return {
            "error": "Stock screener API is not running. Start it with: cd $STOCK_SCREENER_PATH && source .venv/bin/activate && python app.py --port 5004"
        }
    except Exception as e:
        return {"error": f"Failed to get recommendations: {str(e)}"}


@mcp.tool()
async def check_sell_signals(holdings: list[dict] | None = None) -> dict:
    """
    Check current holdings for sell signals (stop-loss, technical breakdown, fundamentals).

    Args:
        holdings: Optional list of holdings with format:
                  [{"symbol": "AAPL", "entry_price": 150, "entry_date": "2024-01-01", "shares": 10}]
                  If omitted, reads from data/inputs/my_stocks.csv

    Returns:
        List of sell recommendations with signal reasons, current price, gain/loss,
        recommendation (SELL/HOLD), and priority (HIGH/MEDIUM/LOW)

    Signals detected:
        - Stop-loss: >12% drop from entry
        - Trailing stop: ATR-based (20-day high - 3×ATR)
        - Technical breakdown: Death cross + RSI<30 + MACD bearish
        - Fundamental issues: Earnings decline, low ROE, high debt
    """
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            payload = {"holdings": holdings} if holdings else {}
            response = await client.post(f"{STOCK_SCREENER_URL}/check_sells/", json=payload)
            response.raise_for_status()
            return response.json()
    except httpx.ConnectError:
        return {
            "error": "Stock screener API is not running. Start it with: cd $STOCK_SCREENER_PATH && source .venv/bin/activate && python app.py --port 5004"
        }
    except Exception as e:
        return {"error": f"Failed to check sell signals: {str(e)}"}


@mcp.tool()
async def get_watchlist() -> dict:
    """
    Get current stock watchlist symbols.

    Returns:
        Dictionary with "symbols" list of ticker symbols
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{STOCK_SCREENER_URL}/watchlist/")
            response.raise_for_status()
            return response.json()
    except httpx.ConnectError:
        return {
            "error": "Stock screener API is not running. Start it with: cd $STOCK_SCREENER_PATH && source .venv/bin/activate && python app.py --port 5004"
        }
    except Exception as e:
        return {"error": f"Failed to get watchlist: {str(e)}"}


@mcp.tool()
async def get_profile(user_id: str = None) -> dict:
    """Get ALL profile facts for a person - identity, preferences, constraints.

    Use this instead of search_memory when you need to know who you're dealing with.
    Returns every profile fact by exact lookup, so nothing is left out. These facts
    are ground truth: they override anything you infer or remember sending before.

    Args:
        user_id: Person to look up - username, alias, or chat ID. Defaults to the primary user.

    Returns:
        Dict with the person's id and the full list of profile facts
    """
    try:
        facts = memory_store.get_profile(user_id)
        return {
            "user_id": memory_store.resolve_user(user_id),
            "fact_count": len(facts),
            "facts": facts,
        }
    except Exception as e:
        return {"error": f"Profile lookup failed: {str(e)}"}


@mcp.tool()
async def search_memory(
    query: str,
    user_id: str = None,
    agent_id: str = None,
    category: str = "episodic",
    limit: int = 10,
) -> dict:
    """Search episodic memory for relevant past context

    For identity facts (what someone likes, does, needs) call get_profile instead -
    this is a similarity search and will not reliably surface every relevant fact.

    Args:
        query: Search query (topic, keyword, question)
        user_id: Person whose memory to search (username, alias, or chat ID)
        agent_id: Optional filter to one agent's memories. These record what that
                  agent did, not facts about the person; use get_profile for those.
        category: "episodic" (default) or "profile", or None for both
        limit: Max results to return

    Returns:
        List of relevant memories with text, score, and metadata
    """
    try:
        results = memory_store.search(
            query=query,
            user_id=user_id,
            agent_id=agent_id,
            category=category,
            limit=limit,
        )
        return {"count": len(results), "results": results}
    except Exception as e:
        return {"error": f"Memory search failed: {str(e)}"}


@mcp.tool()
async def add_memory(
    content: str,
    user_id: str = None,
    agent_id: str = None,
    category: str = "episodic",
) -> dict:
    """Store a new memory, verbatim

    Stored exactly as you write it; identical text is skipped.

    Use category="episodic" (default) for what happened: discoveries, decisions,
    what you sent. Use category="profile" for a durable fact about the person that
    should shape every future message. Phrase profile facts positively - state what
    is true rather than contrasting it with what is not.

    Args:
        content: The memory content to store
        user_id: Person it belongs to (username, alias, or chat ID)
        agent_id: Your bot name
        category: "episodic" (default) or "profile"

    Returns:
        Stored memory details
    """
    try:
        stored = memory_store.add_fact(
            data=content,
            user_id=user_id,
            agent_id=agent_id or "system",
            category=category,
        )
        seen(agent_id, "saved a memory")
        return stored
    except Exception as e:
        return {"error": f"Memory storage failed: {str(e)}"}


@mcp.tool()
async def send_agent_message(
    to_agent: str,
    content: str,
    from_agent: str,
    message_type: str = "note",
) -> dict:
    """Send a message to another terrarium agent

    Use this to delegate tasks, ask questions, leave notes, or reply to other agents.

    Args:
        to_agent: Recipient agent name (cassia, nyx, sage, freya, nigella, anya, pepper, casper)
        content: Your message content
        from_agent: Your agent name
        message_type: Type of message (delegation, question, note, reply, update)

    Returns:
        Confirmation of sent message

    Examples:
        - Delegation: send_agent_message("nigella", "User wants high-protein Italian dinner ideas", "cassia", "delegation")
        - Collaboration: send_agent_message("sage", "Found paper on quantum computing breakthroughs", "nyx", "note")
        - Question: send_agent_message("freya", "What's optimal protein intake for muscle gain?", "cassia", "question")
    """
    try:
        formatted_content = f"@{to_agent} FROM {from_agent} [{message_type}]: {content}"

        memory_store.add_fact(data=formatted_content, agent_id=from_agent, category="episodic")
        memory_store.add_fact(data=formatted_content, agent_id=to_agent, category="episodic")
        seen(from_agent, f"messaged {to_agent}")

        return {
            "status": "sent",
            "to": to_agent,
            "from": from_agent,
            "type": message_type,
            "content": content,
        }
    except Exception as e:
        return {"error": f"Failed to send message: {str(e)}"}


@mcp.tool()
async def get_my_messages(
    agent_id: str,
    limit: int = 10,
    message_type: str = None,
) -> dict:
    """Check for messages sent to you by other agents

    Use this at startup to check your inbox for delegations, questions, or notes from other agents.

    Args:
        agent_id: Your agent name
        limit: Maximum messages to return (default 10)
        message_type: Optional filter by type (delegation, question, note, reply, update)

    Returns:
        Dictionary with message count and list of messages with content and metadata
    """
    try:
        query = f"@{agent_id} FROM"
        if message_type:
            query += f" [{message_type}]"

        messages = memory_store.search(
            query=query,
            agent_id=agent_id,
            category="episodic",
            limit=limit,
        )

        return {
            "agent": agent_id,
            "message_count": len(messages),
            "messages": messages,
        }
    except Exception as e:
        return {"error": f"Failed to get messages: {str(e)}"}


@mcp.tool()
async def get_flavor_graph(dataset: str = "ingredients", ingredient: str | None = None) -> dict:
    """Read raw flavour-graph data from the mise project

    Args:
        dataset: "ingredients" (FlavorDB molecule lists per ingredient) or
            "key_odorants" (researched key aroma compounds per ingredient)
        ingredient: Name to look up (exact match first, then partial; up to 5 records).
            Omit to list the available ingredient names.

    Returns:
        Raw records, or an "error" message if the mise data isn't available.
    """
    return read_flavor_graph(dataset, ingredient)


@mcp.resource("memory://profile/main")
async def get_user_profile() -> str:
    """Get the main user's full profile as a markdown block"""
    try:
        return memory_store.render_profile() or "No profile data found"
    except Exception as e:
        return f"Error loading profile: {str(e)}"


# Goodreads Integration


@mcp.tool()
async def goodreads_get_profile(username: str) -> dict:
    """Get basic profile info for a public Goodreads user.

    Args:
        username: Goodreads username or numeric user ID

    Returns:
        Profile with name, stats (books, reviews, etc.), currently reading list

    Note: Goodreads shut down its API in 2020. This scrapes public profile data.
    The user's profile must be public for this to work.
    """
    scraper = GoodreadsScraper()
    try:
        return await scraper.get_user_profile(username)
    finally:
        await scraper.close()


# Letterboxd Integration


@mcp.tool()
async def letterboxd_get_profile(username: str) -> dict:
    """Get basic profile info for a public Letterboxd user.

    Args:
        username: Letterboxd username

    Returns:
        Profile with name, stats (films, lists, etc.), favorites, recent activity

    Note: Letterboxd's API is not public. This scrapes public profile data.
    The user's profile must be public for this to work.
    """
    scraper = LetterboxdScraper()
    try:
        return await scraper.get_user_profile(username)
    finally:
        await scraper.close()


if __name__ == "__main__":
    mcp.run()
