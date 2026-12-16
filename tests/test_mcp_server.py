"""End-to-end: start the real server over stdio and call it like Claude Desktop would."""

import os
import sys
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parents[1] / "mcp_server" / "server.py"


async def _call(name: str, args: dict):
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)],
                                    env={**os.environ, "DEMO_MODE": "1"})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            result = await session.call_tool(name, args)
            return [t.name for t in tools.tools], result


def test_server_lists_tools_and_answers_over_stdio():
    names, result = anyio.run(_call, "find_trips",
                              {"activity": "hiking", "date": "2026-12-13", "near": "Tivoli",
                               "distance_km_max": 10, "profile": {"experience": "beginner"}})
    assert set(names) == {"find_trips", "list_trips", "get_trip_details", "get_weather", "assess_trip", "get_gear_list"}
    assert not result.is_error
    assert result.structured_content["trips"][0]["trip_id"] == "tivoli-monte-catillo"


def test_invalid_arguments_return_an_error_result_not_a_crash():
    _, result = anyio.run(_call, "find_trips",
                          {"activity": "hiking", "date": "2026-12-13", "profile": {"fitness": "superhuman"}})
    assert result.is_error


def test_assess_trip_over_stdio():
    _, result = anyio.run(_call, "assess_trip",
                          {"trip_id": "terminillo-summit", "date": "2026-12-13",
                           "profile": {"experience": "beginner"}})
    assert not result.is_error
    assert result.structured_content["verdict"] == "not_recommended"
