"""A long-lived `claude` process for voice conversations.

Starting `claude` for every turn restarts every MCP server (about four seconds).
Here one process is started once and each turn is a line on its stdin, so a reply
costs only the model's own time. The agent keeps its persona, tools and memory.
"""

import asyncio
import json
from collections import deque
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parents[3]
TURN_TIMEOUT_SECONDS = 120.0
STREAM_LIMIT = 1 << 24  # init and tool events are large single lines


class AgentError(RuntimeError):
    """The agent answered with an error (as opposed to the process failing)."""


class AgentCrashed(RuntimeError):
    """The process ended or stopped answering."""


class PersistentAgent:
    """One persona's Claude session in a process that stays up between turns."""

    def __init__(
        self,
        persona: str,
        blocked_tools: list[str] | None = None,
        working_dir: Path = ROOT,
        executable: list[str] | None = None,
        turn_timeout: float = TURN_TIMEOUT_SECONDS,
    ) -> None:
        self.persona = persona
        self.blocked_tools = blocked_tools or []
        self.working_dir = working_dir
        self.executable = executable or ["claude"]
        self.turn_timeout = turn_timeout
        self.session: str | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    def _command(self) -> list[str]:
        command = [
            *self.executable,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--dangerously-skip-permissions",
            "--add-dir",
            str(self.working_dir),
        ]
        if self.blocked_tools:
            command += ["--disallowed-tools", *self.blocked_tools]
        if self.session:
            command += ["--resume", self.session]
        else:
            prompt = self.working_dir / ".claude" / "agents" / f"{self.persona.lower()}.md"
            if prompt.exists():
                command += ["--system-prompt-file", str(prompt)]
        return command

    async def _spawn(self) -> None:
        click.secho(f"🚀 starting {self.persona}'s agent", dim=True)
        self._process = await asyncio.create_subprocess_exec(
            *self._command(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.working_dir,
            limit=STREAM_LIMIT,
        )
        self._stderr.clear()
        self._stderr_task = asyncio.ensure_future(self._collect_stderr(self._process))

    async def _collect_stderr(self, process: asyncio.subprocess.Process) -> None:
        stderr = process.stderr
        assert stderr is not None
        while line := await stderr.readline():
            self._stderr.append(line.decode(errors="replace").rstrip())

    async def _ensure_running(self) -> None:
        if self._process is None or self._process.returncode is not None:
            await self._spawn()

    async def _next_event(self, stdout: asyncio.StreamReader) -> dict:
        """The next JSON event from the agent, skipping any non-JSON line."""
        while True:
            line = await stdout.readline()
            if not line:
                raise AgentCrashed("the agent process ended")
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue

    async def _turn(self, text: str) -> str:
        """Send one user message and read events until the agent's result."""
        process = self._process
        assert process is not None and process.stdin is not None and process.stdout is not None
        message = {"type": "user", "message": {"role": "user", "content": text}}
        process.stdin.write((json.dumps(message) + "\n").encode())
        await process.stdin.drain()
        while True:
            event = await self._next_event(process.stdout)
            self.session = event.get("session_id") or self.session
            if event.get("type") == "result":
                if event.get("is_error"):
                    raise AgentError(str(event.get("result") or "the agent reported an error"))
                return str(event.get("result") or "")

    async def _discard(self) -> None:
        """Drop the current process; the next turn starts a fresh one."""
        process, self._process = self._process, None
        if self._stderr_task:
            self._stderr_task.cancel()
        if process and process.returncode is None:
            process.kill()
            await process.wait()

    def _reason(self) -> str:
        return " | ".join(self._stderr) or "no error output"

    async def send(self, text: str) -> str:
        """The agent's reply to one message. A crashed process is restarted once."""
        async with self._lock:
            for attempt in (1, 2):
                try:
                    await self._ensure_running()
                    return await asyncio.wait_for(self._turn(text), self.turn_timeout)
                except (AgentCrashed, TimeoutError, BrokenPipeError, ConnectionResetError) as e:
                    reason = self._reason()
                    await self._discard()
                    if "No conversation found" in reason:
                        self.session = None  # the saved session is gone; start a new one
                    if attempt == 2:
                        raise RuntimeError(f"agent failed ({type(e).__name__}): {reason}") from e
                    click.secho("⚠️  agent process stopped; restarting it", fg="yellow")
        raise AssertionError("unreachable")

    async def close(self) -> None:
        async with self._lock:
            if self._process and self._process.stdin:
                self._process.stdin.close()
            await self._discard()
