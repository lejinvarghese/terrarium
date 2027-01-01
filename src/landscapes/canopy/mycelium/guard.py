"""The intervention guard: what Nyx may do to the ALIEN world, and the log of what it did."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Protocol

READ = "read"
CONTROL = "control"
ADDITIVE = "additive"
PARAMETER = "parameter"
DENIED = "denied"

READ_TOOLS = frozenset(
    {
        "get_simulation_info",
        "get_statistics",
        "get_time_info",
        "list_parameter_groups",
        "get_parameters",
        "list_locations",
        "find_objects",
        "inspect_objects",
        "get_json_format",
        "get_genome",
        "summarize_genomes",
        "read_documentation",
        "take_screenshot",
        "set_view",
        "select_area",
        "select_at",
        "clear_selection",
        "get_selection",
        "copy_selection",
    }
)
CONTROL_TOOLS = frozenset({"run_simulation", "pause_simulation", "step_forward", "set_speed_limit"})
ADDITIVE_TOOLS = frozenset(
    {
        "create_object",
        "create_rectangle",
        "create_hexagon",
        "create_disc",
        "draw_freehand",
        "create_line",
        "create_curve",
        "create_polygon",
        "create_pattern_from_image",
        "create_seed",
        "paste_selection",
        "multiply_selection_random",
        "add_layer",
        "add_radiation_source",
        "clone_location",
    }
)
PARAMETER_TOOLS = frozenset({"set_parameters", "enable_expert_settings"})
DENIED_TOOLS = frozenset(
    {
        # mass operations and genome edits on existing material
        "apply_mass_operations",
        "mass_edit_genomes",
        "inject_genome",
        "change_object",
        # deleting or rewriting the selection
        "delete_selection",
        "glue_selection",
        "connect_selection_to_surroundings",
        "cut_connections",
        "set_selection_velocity",
        "set_selection_angular_velocity",
        "uniform_selection_velocities",
        "fix_selection",
        "color_selection",
        "set_selection_sticky",
        "move_selection",
        "rotate_selection",
        "relax_selection",
        "apply_force",
        "multiply_selection_grid",
        "undo_multiplication",
        # resetting, rewinding or replacing the world
        "create_simulation",
        "resize_world",
        "load_simulation",
        "load_flashback",
        "create_flashback",
        "step_backward",
        "reset_parameters",
        "load_parameters",
        "delete_location",
        "move_location",
        # files and network outside the cell
        "save_simulation",
        "save_parameters",
        "save_genome",
        "list_network_resources",
        "download_network_resource",
        "upload_simulation",
    }
)

CLASSIFICATION: dict[str, str] = {
    **dict.fromkeys(READ_TOOLS, READ),
    **dict.fromkeys(CONTROL_TOOLS, CONTROL),
    **dict.fromkeys(ADDITIVE_TOOLS, ADDITIVE),
    **dict.fromkeys(PARAMETER_TOOLS, PARAMETER),
    **dict.fromkeys(DENIED_TOOLS, DENIED),
}
LOGGED_KINDS = frozenset({ADDITIVE, PARAMETER})


class InterventionRefused(Exception):
    """Raised when a tool call is denied, unknown or lacks a reason."""


class ToolClient(Protocol):
    """The part of an MCP client the guard needs."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Call one MCP tool and return its result."""


def classify(tool: str) -> str:
    """The class of a tool; anything not listed is denied."""
    return CLASSIFICATION.get(tool, DENIED)


class GuardedAlien:
    """Lets Nyx call read-only tools, run controls and additive edits, and nothing else.

    Every additive or parameter call needs a non-empty reason and is appended to
    interventions.jsonl with a timestamp, the tool and its arguments. Parameter changes
    also record the values before and after. Unknown tool names are refused.
    """

    def __init__(self, client: ToolClient, log_path: Path | str) -> None:
        self.client = client
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    async def call(
        self, tool: str, arguments: dict[str, Any] | None = None, *, reason: str = ""
    ) -> Any:
        """Call a tool if its class allows it; raise InterventionRefused otherwise."""
        arguments = dict(arguments or {})
        kind = classify(tool)
        if tool not in CLASSIFICATION:
            raise InterventionRefused(f"{tool}: unknown tool, refused by default")
        if kind == DENIED:
            raise InterventionRefused(f"{tool}: deletes or overwrites existing material")
        if kind not in LOGGED_KINDS:
            return await self.client.call_tool(tool, arguments)
        if not isinstance(reason, str) or not reason.strip():
            raise InterventionRefused(f"{tool}: an intervention needs a non-empty reason")

        record: dict[str, Any] = {
            "timestamp": time.time(),
            "tool": tool,
            "arguments": arguments,
            "reason": reason.strip(),
        }
        if kind == PARAMETER:
            record["old_values"] = await self._current_values(tool, arguments)
        result = await self.client.call_tool(tool, arguments)
        if kind == PARAMETER:
            record["new_values"] = await self._current_values(tool, arguments)
        self._log(record)
        return result

    async def _current_values(self, tool: str, arguments: dict[str, Any]) -> Any:
        """Parameter values the call touches, read through get_parameters per group."""
        if tool != "set_parameters":
            return None
        values = {}
        for change in arguments.get("changes", []):
            path = change.get("path", "")
            group = path.split(".")[0]
            query = {"group": group}
            if "location" in change:
                query["location"] = change["location"]
            try:
                values[path] = _pick(await self.client.call_tool("get_parameters", query), path)
            except Exception as error:  # noqa: BLE001 - logging must not block the change
                values[path] = f"unreadable: {error}"
        return values

    def _log(self, record: dict[str, Any]) -> None:
        with self.log_path.open("a") as handle:
            handle.write(json.dumps(record, default=str) + "\n")

    def __getattr__(self, tool: str):  # noqa: D105
        if tool.startswith("_"):
            raise AttributeError(tool)

        async def invoke(arguments: dict[str, Any] | None = None, *, reason: str = "") -> Any:
            return await self.call(tool, arguments, reason=reason)

        return invoke


def _pick(result: Any, path: str) -> Any:
    """The entry for a parameter path in a get_parameters result, else the whole text."""
    from .recorder import result_text

    text = result_text(result)
    try:
        data = json.loads(text)
    except ValueError:
        return text
    found = _find(data, path)
    return data if found is _MISSING else found


_MISSING = object()


def _children(node: Any) -> list[Any]:
    if isinstance(node, dict):
        return list(node.values())
    return node if isinstance(node, list) else []


def _find(node: Any, path: str) -> Any:
    if isinstance(node, dict) and node.get("path") == path:
        return node.get("value", node)
    for child in _children(node):
        found = _find(child, path)
        if found is not _MISSING:
            return found
    return _MISSING
