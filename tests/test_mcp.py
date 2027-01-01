"""Use the public MCP client over stdio, without a model or network."""

import asyncio
import json
import sys

import pytest

pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BUILTINS = {"search_products", "shenzhen_coverage", "demo_series", "demo_overlap", "software_plan"}


async def exercise(cwd, *, workspace, online):
    args = ["-I", "-B", "-m", "grits_agent"]
    if workspace:
        args.extend(["--workspace", str(cwd)])
    args.append("mcp")
    if online:
        args.append("--online")
    params = StdioServerParameters(command=sys.executable, args=args, cwd=str(cwd))
    async with stdio_client(params) as io, ClientSession(*io) as session:
        await session.initialize()
        offered = (await session.list_tools()).tools
        keys = {tool.name for tool in offered}
        expected = BUILTINS | ({"local_catalog", "query_series", "local_case"} if workspace else set())
        assert keys == expected | ({"online_plan"} if online else set())
        for tool in offered:
            assert tool.annotations.readOnlyHint
            assert tool.annotations.openWorldHint is (tool.name == "online_plan")
            assert not set(tool.inputSchema["properties"]) & {"confirm", "job_id", "max_mib"}
            assert not set(tool.inputSchema["properties"]) & {"path", "root", "workspace", "command", "url"}
        prompt = await session.get_prompt("investigate", {"question": "Which months passed?"})
        assert prompt.messages

        async def call(name, **params):
            reply = await session.call_tool(name, params)
            assert not reply.isError, reply.content
            assert str(cwd) not in json.dumps(reply.structuredContent)
            return reply.structuredContent

        assert (await call("shenzhen_coverage"))["any_pass"] == 89
        assert (await call("shenzhen_coverage", start="2025-09", stop="2025-11"))["expected"] == 2
        assert (await call("demo_series", month="2025-12"))["mode"] == "synthetic"
        assert (await call("demo_overlap", sources=["s1", "s2"]))["all_pass"] == 1
        assert len((await call("software_plan", profile="all"))["providers"]) == 12
        assert len((await call("search_products", term="temperature"))["products"]) == 2
        assert (await session.call_tool("install", {})).isError
        if not workspace:
            assert (await session.call_tool("local_catalog", {})).isError
            return
        catalog = await call("local_catalog")
        assert catalog["variables"] == ["s1.vv"] and "ntl.a3" in catalog["plannable"]
        point = {"lon": 2.0, "lat": 1.0, "start": "2025-01-01", "end": "2025-02-01", "variables": ["s1.vv"]}
        if online:
            # Registered tables are local-only. The MCP round trip never needs public connectivity.
            result = await call("online_plan", **point, point_cube=True)
            assert not result["remote_checked"] and not result["jobs"]
            assert result["mode"] == "online_plan" and result["confirmation_required"]
            assert "sensitive-id" not in json.dumps(result)
            native = await call("online_plan", **point, build=True)
            assert not native["remote_checked"] and not native["download_started"]
            for operation in ("handoff", "build"):
                assert (await session.call_tool(operation, {})).isError
        assert "records" not in (await call("query_series", **point))["series"]["s1.vv"]
        response = await call("query_series", **point, view="records")
        assert response["series"]["s1.vv"]["records"][0]["value"] == 0
        assert "sensitive-id" not in json.dumps(response)
        planned = await call("query_series", **dict(point, variables=["s1.vv", "ntl.a3"]), view="plan")
        assert planned["series"]["s1.vv"]["origin"] == "table"
        assert [item["source"] for item in planned["searches"]] == ["ntl"]
        assert "sensitive-id" not in json.dumps(planned) and not planned["remote_checked"]
        error = await session.call_tool("local_case", {})
        assert error.isError and "sensitive-id" not in str(error.content)


@pytest.mark.parametrize("workspace,online", [(False, False), (True, False), (True, True)])
def test_real_stdio_session(tmp_path, workspace, online):
    from grits_agent import GRiTS

    client = GRiTS(tmp_path)
    client.init()
    (tmp_path / "series.csv").write_text(
        "variable,lon,lat,window_m,date,unit,support,valid,total,value,id\n"
        "s1.vv,2,1,0,2025-01-01,dB,monthly,1,1,0,sensitive-id\n"
    )
    client.add("table", tmp_path)
    asyncio.run(exercise(tmp_path, workspace=workspace, online=online))
