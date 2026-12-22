"""MCP mode: the tool list, the translation to CLI arguments, and a real stdio session."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import anyio
import click
import pytest
from mcp import Client, StdioServerParameters, types

from progeta_cli import mcp_server, mcp_tools
from progeta_cli.cli import cli, run
from progeta_cli.commands.schema import describe
from progeta_cli.mcp_server import ArgumentError, Tool, build_argv, find_command

BY_COMMAND = {t.command: t for t in mcp_tools.TOOLS}
FILE_PARAMETERS = {"attach", "log", "output", "save_html", "source", "text_file"}


def argv(command: str, **arguments: Any) -> list[str]:
    return build_argv(BY_COMMAND[command], find_command(cli, command), arguments)[0]


def child_env(tmp_path: Path) -> dict[str, str]:
    kept = {k: v for k, v in os.environ.items() if not k.startswith("PROGETA_")}
    return {
        **kept,
        "PROGETA_CONFIG_DIR": str(tmp_path / "config"),
        "PROGETA_STATE_DIR": str(tmp_path / "state"),
        "PROGETA_BROWSER": "/nonexistent/chrome",
        "PROGETA_URL": "https://example.progeta.com",
    }


def session(
    calls: list[tuple[str, dict[str, Any]]], env: Mapping[str, str], *flags: str
) -> tuple[list[types.Tool], list[types.CallToolResult], str | None]:
    """Start the real server as a client would, list its tools and make ``calls``."""

    async def main() -> tuple[list[types.Tool], list[types.CallToolResult], str | None]:
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "progeta_cli", "mcp", *flags], env=dict(env)
        )
        with anyio.fail_after(60):
            async with Client(params) as client:
                tools = (await client.list_tools()).tools
                results = [await client.call_tool(name, args) for name, args in calls]
                return tools, results, client.instructions

    return anyio.run(main)


def text(result: types.CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    return block.text


# ------------------------------------------------------------------------------ tool list


def test_every_command_is_exposed_or_excluded_on_purpose() -> None:
    commands = {c["command"].split(" ", 1)[1] for c in describe(cli, ["progeta"])}
    assert set(BY_COMMAND) | set(mcp_tools.EXCLUDED) == commands
    assert not set(BY_COMMAND) & set(mcp_tools.EXCLUDED)


@pytest.mark.parametrize("tool", mcp_tools.TOOLS, ids=lambda t: t.name)
def test_tools_are_consistent_with_the_cli(tool: Tool) -> None:
    command = find_command(cli, tool.command)
    names = [mcp_server.parameter_name(p) for p in command.params]
    assert len(names) == len(set(names))
    assert set(tool.hide) <= set(names)
    assert set(tool.help) <= set(names)
    # A command that can write asks for confirmation, and is never announced as read-only.
    assert ("yes" in names) == (tool.access != "read")
    # No tool can read or write arbitrary local files.
    for param in mcp_server.exposed_parameters(tool, command).values():
        assert not isinstance(param.type, click.Path | click.File)
        assert mcp_server.parameter_name(param) not in FILE_PARAMETERS


def test_instructions_fit_the_limit_of_the_clients() -> None:
    assert 0 < len(mcp_tools.INSTRUCTIONS) <= 2048


def test_list_tools_prints_the_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--format", "json", "mcp", "--list-tools"]) == 0
    tools = json.loads(capsys.readouterr().out)["tools"]
    assert [t["name"] for t in tools] == [t.name for t in mcp_tools.TOOLS]


def test_missing_extra_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for module in ("mcp", "mcp.server.lowlevel", "fastmcp"):
        monkeypatch.setitem(sys.modules, module, None)
    monkeypatch.delitem(sys.modules, "progeta_cli.mcp_http", raising=False)
    monkeypatch.delattr("progeta_cli.mcp_http", raising=False)
    for flags, extra in (([], "mcp]"), (["--http"], "remote]")):
        assert run(["--format", "json", "mcp", *flags]) == 2
        error = json.loads(capsys.readouterr().err)["error"]
        assert error["reason"] == "missingDependency"
        assert extra in error["hint"]


# ------------------------------------------------------------------------------ arguments


def test_arguments_become_flags() -> None:
    assert argv("absences team", **{"from": "today", "user": ["rossi", "bianchi"]}) == [
        "--format=json",
        *("absences", "team", "--from=today", "--user=rossi", "--user=bianchi"),
    ]
    assert argv("absences list", approved=False)[3:] == ["--pending"]
    assert argv("absences list", approved=True)[3:] == ["--approved"]


def test_values_cannot_become_options() -> None:
    assert argv("absences request", **{"kind": "--yes", "from": "--yes"})[3:] == [
        "--from=--yes",
        "--",
        "--yes",
    ]


def test_bad_arguments_are_rejected() -> None:
    command = "absences request"
    with pytest.raises(ArgumentError, match="Unknown"):
        argv(command, **{"kind": "ferie", "from": "today"}, nope=1)
    with pytest.raises(ArgumentError, match="Missing"):
        argv(command)
    with pytest.raises(ArgumentError, match="single value"):
        argv(command, **{"kind": ["a", "b"], "from": "today"})
    with pytest.raises(ArgumentError, match="NUL"):
        argv(command, **{"kind": "a\0b", "from": "today"})


# ------------------------------------------------------------------------------ execution


def test_timeout_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    async def main(writes: bool) -> mcp_server.Outcome:
        return await mcp_server.run_cli(
            ["schema"], b"", env=os.environ, timeout=0.001, writes=writes
        )

    outcome = anyio.run(main, True)
    assert outcome.is_error
    assert "may have been applied" in outcome.texts[0]
    assert "--timeout" in anyio.run(main, False).texts[0]


def test_session_over_stdio(tmp_path: Path) -> None:
    tools, results, instructions = session(
        [
            ("progeta_auth_status", {"offline": True}),
            ("progeta_absences_balance", {}),
            ("progeta_auth_login", {}),
        ],
        child_env(tmp_path),
    )
    assert instructions == mcp_tools.INSTRUCTIONS
    assert [t.name for t in tools] == [t.name for t in mcp_tools.TOOLS]
    _, signed_out, unknown = results
    assert signed_out.is_error
    assert json.loads(text(signed_out))["error"]["exitCode"] == 2
    assert json.loads(text(unknown))["error"]["reason"] == "unknownTool"


def test_read_only_session(tmp_path: Path) -> None:
    tools, results, _ = session(
        [("progeta_absences_request", {"kind": "ferie", "from": "today", "yes": True})],
        child_env(tmp_path),
        "--read-only",
    )
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert results[0].is_error
