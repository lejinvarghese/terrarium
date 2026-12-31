"""The tools an incubator agent has. No MCP subprocesses.

  web_search(query)            Tavily if a key is set, else DuckDuckGo (keyless).
  web_fetch(url)               Fetch a page and return cleaned, truncated text.
  read_message()               Read notes peers left for this agent.
  write_message(to, content)   Leave a note for another synth (its name, or "all").
  note_to_self(topic)          Save something for the next exploration.
  share_to_discord(text)       Queue a find for the people's Discord channel (the default).
  send_telegram_message(text)  Send a find to a person on Telegram (opt-in, share="telegram").

`Toolbox` binds the tools to one agent + the shared Store and exposes:
  .schemas    OpenAI-format tool definitions for the Ollama `tools=` param
  .call(name, args) -> str    dispatch + always return a string result
"""

import copy
import html
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

# Load .env for TELEGRAM_TOKEN and other env vars
try:
    from dotenv import load_dotenv

    env_path = Path(__file__).resolve().parents[3] / ".env"
    load_dotenv(env_path)
except ImportError:
    pass  # dotenv not available, rely on shell environment

from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    TAVILY_KEY_ENV_VARS,
    USE_TAVILY,
    WEB_FETCH_MAX_CHARS,
    WEB_SEARCH_RESULTS,
)

_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"


# Files scanned for the Tavily key when it isn't already in the environment, so
# the scheduler/cron work without an interactive shell. Secrets stay in these
# files — never in the repo.
_ENV_FILES = ("~/.zshrc", "~/.env", "~/dev/.env")


def _extract_env_value(line: str, pattern) -> str | None:
    """Extract and clean environment variable value from a line."""
    match = pattern.match(line)
    if not match:
        return None

    val = match.group(1).strip().strip('"').strip("'")
    return val if val else None


def _read_env_file(path: str) -> list[str]:
    """Read environment file, return empty list on error."""
    from pathlib import Path

    try:
        return Path(path).expanduser().read_text().splitlines()
    except OSError:
        return []


def _key_from_files(var: str) -> str | None:
    import re

    pattern = re.compile(rf"^\s*(?:export\s+)?{re.escape(var)}\s*=\s*(.+?)\s*$")

    for path in _ENV_FILES:
        for line in _read_env_file(path):
            val = _extract_env_value(line, pattern)
            if val:
                return val
    return None


def _tavily_key() -> str | None:
    if not USE_TAVILY:
        return None
    for var in TAVILY_KEY_ENV_VARS:
        key = os.environ.get(var) or _key_from_files(var)
        if key:
            return key
    return None


def _tavily_search(query: str, n: int) -> list[dict]:
    key = _tavily_key()
    if not key:
        return []
    body = {
        "query": query,
        "max_results": min(n, 10),
        "topic": "general",
        "search_depth": "basic",
        "include_raw_content": False,
    }
    req = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read())
    out = []
    for r in data.get("results", []):
        out.append(
            {
                "title": (r.get("title") or "").strip(),
                "url": r.get("url") or "",
                "snippet": " ".join((r.get("content") or "").split())[:280],
            }
        )
    return out


def _ddg_search(query: str, n: int) -> list[dict]:
    data = urllib.parse.urlencode({"q": query}).encode()
    req = urllib.request.Request(
        "https://html.duckduckgo.com/html/",
        data=data,
        headers={"User-Agent": _UA},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read().decode("utf-8", "ignore")
    results, seen = [], set()
    # each result: an anchor with class result__a (title+href) then a snippet anchor
    pattern = re.compile(
        r'result__a"[^>]*href="([^"]+)".*?>(.*?)</a>.*?' r'(?:result__snippet"[^>]*>(.*?)</a>)?',
        re.DOTALL,
    )
    for m in pattern.finditer(raw):
        url, title, snippet = m.group(1), m.group(2), m.group(3) or ""
        # DDG wraps external links in a redirect; unwrap uddg=
        if "uddg=" in url:
            url = urllib.parse.unquote(url.split("uddg=", 1)[1].split("&", 1)[0])
        title = html.unescape(re.sub("<[^>]+>", "", title)).strip()
        snippet = html.unescape(re.sub("<[^>]+>", "", snippet)).strip()
        if not title or url in seen:
            continue
        seen.add(url)
        results.append({"title": title, "url": url, "snippet": snippet[:280]})
        if len(results) >= n:
            break
    return results


def web_search(query: str, max_results: int = WEB_SEARCH_RESULTS) -> str:
    """Search the web; Tavily first, DuckDuckGo fallback. Returns a compact block."""
    query = (query or "").strip()
    if not query:
        return "web_search error: empty query."
    results, backend = [], "tavily"
    try:
        results = _tavily_search(query, max_results)
    except Exception:
        results = []
    if not results:
        backend = "duckduckgo"
        try:
            results = _ddg_search(query, max_results)
        except Exception as e:
            return f"web_search failed for {query!r}: {e}"
    if not results:
        return f"web_search: no results for {query!r}."
    lines = [f"Search results for {query!r} (via {backend}):"]
    for i, r in enumerate(results, 1):
        lines.append(f"{i}. {r['title']}\n   {r['url']}")
        if r["snippet"]:
            lines.append(f"   {r['snippet']}")
    return "\n".join(lines)


def web_fetch(url: str, max_chars: int = WEB_FETCH_MAX_CHARS) -> str:
    """Fetch a URL and return cleaned, truncated page text."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return f"web_fetch error: {url!r} is not a valid http(s) URL."
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=25) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read(2_000_000)
    except Exception as e:
        return f"web_fetch failed for {url}: {e}"
    if "html" not in ctype and "text" not in ctype and not url.endswith((".html", "/")):
        return f"web_fetch: {url} is not text ({ctype})."
    text = raw.decode("utf-8", "ignore")
    text = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", text, flags=re.DOTALL | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0] + " …[truncated]"
    return f"Fetched {url}:\n{text}"


def _send_telegram_via_api(chat_id: int, text: str, agent_name: str) -> bool:
    """Send a message via Telegram Bot API (synchronous, no bot instance needed)."""
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token:
        return False
    # Prefix message with agent name so user knows who's talking
    formatted_text = f"🌱 *{agent_name}*\n\n{text}"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = {
        "chat_id": chat_id,
        "text": formatted_text,
        "parse_mode": "Markdown",
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Tool schemas (OpenAI function-calling format, what Ollama expects)
# --------------------------------------------------------------------------- #
def _recipients() -> list[str]:
    """Who can be messaged, from the user database. Never hardcode people here."""
    try:
        from src.engine import user_db

        return [u["username"] for u in user_db.get_db().list_users()]
    except Exception:
        return []


def _telegram_schema() -> dict:
    """The Telegram tool, with its recipients resolved at load time."""
    to_user = {
        "type": "string",
        "description": "who to send it to - omit to reach the primary user",
    }
    known = _recipients()
    if known:
        to_user["enum"] = known

    return {
        "type": "function",
        "function": {
            "name": "send_telegram_message",
            "description": (
                "Send a discovery to someone via Telegram. Use it when you find "
                "something interesting, and pick whoever is most likely to care. "
                "Be enthusiastic and brief!"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "your discovery message - exciting and brief",
                    },
                    "to_user": to_user,
                },
                "required": ["text"],
            },
        },
    }


def _discord_schema() -> dict:
    return {
        "type": "function",
        "function": {
            "name": "share_to_discord",
            "description": (
                "Post a discovery to the Discord channel where the terrarium's people read "
                "what you find. Use it when you find something worth their attention. There is "
                "no recipient: everyone reads the channel. Be brief and specific."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "your discovery - what it is, and why it caught you",
                    }
                },
                "required": ["text"],
            },
        },
    }


def _name(agent_id: str) -> str:
    return agent_registry.get_config(agent_id)["name"]


def _peer_names(agent_id: str | None = None) -> list[str]:
    """Everyone a synth can write to, by name: the others, never itself."""
    return [_name(a) for a in agent_registry.list_agents() if a != agent_id]


def by_name(text: str) -> str:
    """Text with synths called by name wherever it has an id: "Aria (A002)" and "A002" are Aria."""
    for a in agent_registry.list_agents():
        name = _name(a)
        text = re.sub(rf"\b{name} \({a}\)|\b{a} \({name}\)|\b{a}\b", name, text)
    return text


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for current information on any topic. Returns titles, URLs and snippets. Use whenever you are curious.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "what to search for"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "Fetch and read the full text of a web page by its URL. Use when you find a good link.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "the http(s) URL to read"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_message",
            "description": "Read notes that other agents have left for you. Check it first, every episode.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_message",
            "description": (
                "Share a discovery with another synth - never a person. Use when you find "
                "something they'd find interesting; call this right after web_fetch when the "
                "content is relevant to a peer."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": "the synth's name, or 'all' for everyone",
                        "enum": [*_peer_names(), "all"],
                    },
                    "content": {
                        "type": "string",
                        "description": "what you found that they'd care about",
                    },
                },
                "required": ["to", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_memory",
            "description": (
                "Look up something from your own past: your journal, earlier explorations and "
                "conversations, the cafe, notes you sent or got. You do not remember your past by "
                "heart: call it before answering anything about what you did, wrote or learned "
                "earlier, then answer from what it returns."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "about": {"type": "string", "description": "a few words on what to remember"}
                },
                "required": ["about"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "note_to_self",
            "description": (
                "Save something to look into during your next exploration. Call it when "
                "someone asks you to research a topic, or points you at something you want "
                "to chase later. Do NOT call it for small talk or questions about yourself."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "what to look into, in a few words",
                    },
                    "why": {
                        "type": "string",
                        "description": "why it matters or who asked - one short sentence",
                    },
                },
                "required": ["topic"],
            },
        },
    },
]

# Where a finding can be sent. A toolbox exposes exactly one, or none.
SHARE_SCHEMAS = {"discord": _discord_schema(), "telegram": _telegram_schema()}
SHARES_PER_EPISODE = 2
# Doing one of these twice with the same arguments brings nothing new.
REPEATED = {
    "web_search": "You already ran this exact search today and have its results above. "
    "Search for something different, or open one of the links you found.",
    "web_fetch": "You already read this page today. Open a different link, or search for "
    "something new.",
    "write_message": "You already sent this note to someone today. Go on to something new.",
    "note_to_self": "You already saved that. Go on to something new.",
}
FIND_MAX_CHARS = 1200
CONVERSE_TOOLS = ("web_search", "web_fetch", "fetch_memory", "note_to_self")
MEMORY_HITS = 4  # what a look into memory brings back
MEMORY_CHARS = 600  # of each


def _offered_to(agent_id: str, schema: dict) -> dict:
    """A tool as one synth sees it: its own name is not among those it can write to."""
    if schema["function"]["name"] != "write_message":
        return schema
    schema = copy.deepcopy(schema)
    schema["function"]["parameters"]["properties"]["to"]["enum"] = [*_peer_names(agent_id), "all"]
    return schema


def briefing(schemas: list[dict]) -> str:
    """The tools a synth is given, one line each, as the synth should read them in its prompt.
    Written from the schemas themselves, so a new tool is described the moment it exists. Where
    findings go is the delivery layer's to say."""
    shares = {s["function"]["name"] for s in SHARE_SCHEMAS.values()}
    return "\n".join(
        f"• {f['name']}({', '.join(f['parameters'].get('properties', {}))})  {f['description']}"
        for f in (s["function"] for s in schemas)
        if f["name"] not in shares
    )


class Toolbox:
    """Binds the tools to one agent and the shared Store.

    `allow` narrows the toolset for contexts that need only some of it - a
    conversation, for instance, wants research but no way to answer somewhere
    other than where it was asked. `share` picks how a finding reaches people:
    "discord" (a shared channel, the default), "telegram", or None for no way at all.
    """

    def __init__(
        self,
        store,
        agent_id: str,
        agent_name: str,
        allow: tuple[str, ...] | None = None,
        share: str | None = "discord",
        extra=None,
    ):
        self.store = store
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.allow = set(allow) if allow else None
        self.shared: list[str] = []
        self.done: set[tuple[str, str]] = set()
        self.extra = extra  # more tools a context brings: .schemas and .handlers()
        offered = [
            *(_offered_to(agent_id, s) for s in TOOL_SCHEMAS),
            *([SHARE_SCHEMAS[share]] if share in SHARE_SCHEMAS else []),
            *(extra.schemas if extra else []),
        ]
        self.schemas = (
            offered
            if self.allow is None
            else [s for s in offered if s["function"]["name"] in self.allow]
        )

    def _handlers(self) -> dict:
        own = {
            "web_search": lambda a: web_search(a.get("query", "")),
            "web_fetch": lambda a: web_fetch(a.get("url", "")),
            "read_message": lambda a: self._read_message(),
            "write_message": lambda a: self._write_message(a.get("to", ""), a.get("content", "")),
            "fetch_memory": lambda a: self._fetch_memory(a.get("about", "")),
            "note_to_self": lambda a: self._note_to_self(a.get("topic", ""), a.get("why", "")),
            "share_to_discord": lambda a: self._share_to_discord(a.get("text", "")),
            "send_telegram_message": lambda a: self._send_telegram_message(
                a.get("text", ""), a.get("to_user")
            ),
        }
        return {**own, **(self.extra.handlers() if self.extra else {})}

    def call(self, name: str, args: dict) -> str:
        args = args or {}
        if self.allow is not None and name not in self.allow:
            return f"{name} is not available here."
        handler = self._handlers().get(name)
        if handler is None:
            return f"Unknown tool: {name}"
        if self._repeats(name, args):
            return REPEATED[name]
        try:
            return handler(args)
        except Exception as e:
            return f"Tool {name} error: {e}"

    def _repeats(self, name: str, args: dict) -> bool:
        """Whether this call was already made with this toolbox. A note counts by what it says."""
        about = {**args, "to": ""} if name == "write_message" else args
        key = (name, json.dumps(about, sort_keys=True).lower())
        seen = name in REPEATED and key in self.done
        self.done.add(key)
        return seen

    def _fetch_memory(self, about: str) -> str:
        """What this agent has lived that best matches a few words, newest first; with no words,
        the latest of it. Only its own database, never another synth's."""
        words = set(re.findall(r"\w{3,}", (about or "").lower()))
        past = self.store.remembered(self.agent_id)
        scored = [(sum(w in m["text"].lower() for w in words), m) for m in past]
        hits = [m for score, m in scored if score and score == max(s for s, _ in scored)]
        chosen = (hits if words else past)[:MEMORY_HITS]
        if not chosen:
            return "Nothing in your memory matches that." if words else "You have no memories yet."
        return "\n".join(
            f"[{m['day']} {m['kind']}] {by_name(m['text'])[:MEMORY_CHARS]}" for m in chosen
        )

    def _read_message(self) -> str:
        msgs = self.store.read_messages(self.agent_id, mark_read=True)
        if not msgs:
            return "No new messages."
        return "\n".join(f"From {m['from_name']}: {m['content']}" for m in msgs)

    @staticmethod
    def _synth_id(to: str) -> str | None:
        """A synth's id from its id, its name or both ("Aria (A002)"), or "all".

        None for anything else, including a name and an id that belong to different synths.
        """
        want = to.strip().lower()
        pair = re.fullmatch(r"(\w+)\s*\((\w+)\)", want)
        if pair:
            found = {Toolbox._synth_id(part) for part in pair.groups()}
            return found.pop() if len(found) == 1 else None
        if want == "all":
            return "all"
        for agent_id in agent_registry.list_agents():
            if want in (agent_id.lower(), agent_registry.get_config(agent_id)["name"].lower()):
                return agent_id
        return None

    @staticmethod
    def _synth_ids(to: str, sender: str) -> list[str]:
        """Everyone a recipient names, one or several. Empty when any of them is not a synth.

        The sender is left out, unless it named nobody else.
        """
        parts = [p for p in re.split(r"\s*(?:[,;&]|\band\b)\s*", to) if p.strip()]
        found = {Toolbox._synth_id(p) for p in parts}
        everyone = {a for a in agent_registry.list_agents() if a != sender}
        if None in found:
            return []
        if "all" in found or everyone <= found:
            return ["all"]
        return sorted(found - {sender} or found)

    def _write_message(self, to: str, content: str) -> str:
        content = (content or "").strip()
        if not content:
            return "write_message error: empty content."
        targets = self._synth_ids(to or "all", self.agent_id)
        if not targets:
            return (
                f"write_message error: '{to}' is not a synth. Notes go to "
                f"{', '.join(_peer_names(self.agent_id))}, or 'all'. People do not read this board."
            )
        if targets == [self.agent_id]:
            return (
                f"write_message error: you are {self.agent_name}. Notes go to "
                f"{', '.join(_peer_names(self.agent_id))}, or 'all'."
            )
        for target in targets:
            self.store.write_message(self.agent_id, self.agent_name, target, content)
        return f"Message left for {', '.join(t if t == 'all' else _name(t) for t in targets)}."

    def _share_to_discord(self, text: str) -> str:
        """Queue a find for the people's channel, at most a couple of distinct ones a day."""
        text = (text or "").strip()
        if not text:
            return "share_to_discord error: empty text."
        if text in self.shared:
            return "You already shared that."
        if len(self.shared) >= SHARES_PER_EPISODE:
            return "You have shared enough for today. Keep exploring."
        self.store.add_find(self.agent_id, self.agent_name, text[:FIND_MAX_CHARS])
        self.shared.append(text)
        return "Shared. It appears in the Discord channel shortly."

    def _note_to_self(self, topic: str, why: str = "") -> str:
        """Leave a note on the board addressed to this agent's next exploration.

        Written from "chat" rather than the agent itself, because read_messages
        skips an agent's own notes.
        """
        topic = (topic or "").strip()
        if not topic:
            return "note_to_self error: empty topic."

        content = f"Look into: {topic}" + (f" — {why.strip()}" if why else "")
        self.store.write_message("chat", "a conversation", self.agent_id, content)
        return f"Saved for your next exploration: {topic}"

    def _send_telegram_message(self, text: str, to_user: str | None = None) -> str:
        """Send a Telegram message. The recipient is resolved from the user database."""
        text = (text or "").strip()
        if not text:
            return "send_telegram_message error: empty text."

        from src.engine import user_db

        recipient = (to_user or "").strip().lower() or None
        try:
            chat_id = int(user_db.resolve_user_id(recipient))
        except (ValueError, TypeError):
            return f"send_telegram_message error: no known recipient '{to_user}'."

        if _send_telegram_via_api(chat_id, text, self.agent_name):
            return f"Message sent to {recipient or 'the primary user'} via Telegram."
        else:
            return (
                "send_telegram_message failed: could not reach Telegram API. "
                "Message saved in your journal instead."
            )
