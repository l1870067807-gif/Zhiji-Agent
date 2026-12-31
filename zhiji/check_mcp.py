"""Exercise the installed SDK client and server over stdio. Does not print PC data."""
from pathlib import Path
import sys
import asyncio
import json
import site

HERE = Path(__file__).resolve().parent
site.addsitedir(str(HERE.parent/"runtime/zhiji-mcp"))
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    config = dict(command=sys.executable,args=["-I","-B","-X","utf8",str(HERE/"mcp_server.py")])
    cases = {"pc_profile":({"component":"cpu"},"处理器"),"performance_sample":({},"CPU"),
             "power_plan":({},"电源计划"),"storage_status":({},"物理盘"),
             "event_summary":({},"近 7 天"),
             "upgrade_plan":({"budget_cny":2000,"usage":"本地AI"},"非实时报价")}
    async with stdio_client(StdioServerParameters(**config)) as pipes:
        async with ClientSession(*pipes) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == set(cases)
            assert all(t.annotations.readOnlyHint for t in tools)
            for name,(args,expected) in cases.items():
                result = await client.call_tool(name, args)
                assert not result.isError and expected in result.content[0].text, name
                print("OK",name,flush=True)
            for name,args in [("pc_profile",{"component":"invalid"}),("upgrade_plan",{"usage":"游戏","budget_cny":-1}),("repair",{})]:
                result = await client.call_tool(name,args)
                assert result.isError, name
                print("Rejected",name,flush=True)


if __name__ == "__main__":
    async def bounded():
        await asyncio.wait_for(check(),timeout=55)
    asyncio.run(bounded())
