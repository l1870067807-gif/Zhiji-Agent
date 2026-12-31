"""Local stdio only. The MCP process has no chat/repair dispatcher or history API."""
from pathlib import Path
import os
import site
import sys
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
site.addsitedir(str(ROOT/"runtime/zhiji-mcp"))
sys.path[:0] = [str(ROOT), str(ROOT/"rag")]
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from zhiji import inventory, react, advisor

server = FastMCP("Zhiji", log_level="ERROR")
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


@server.tool(annotations=READ)
def pc_profile(component: Literal["all","cpu","gpu","memory","board","disks","os"]="all") -> str:
    """Read installed hardware and Windows version without serial numbers or paths."""
    return inventory.read_profile(component)


def summary(reader):
    item = reader()
    return item.evidence + ("\n" + item.advice if item.advice else "")


@server.tool(annotations=READ)
def performance_sample() -> str:
    """Sample system load for three seconds. No process names or PIDs returned."""
    return summary(react.load)


@server.tool(annotations=READ)
def storage_status() -> str:
    """Read disk health status and fixed volume capacity, without file lists."""
    item = react.storage()
    return ("优先备份并核实设备。\n" if item.urgent else "") + item.evidence + item.advice


@server.tool(annotations=READ)
def event_summary() -> str:
    """Count selected system events in the last seven days. No raw messages."""
    item = react.events()
    return ("优先备份并核实设备。\n" if item.urgent else "") + item.evidence + item.advice


@server.tool(annotations=READ)
def power_plan() -> str:
    """Get the current power plan name."""
    return react.power().evidence


@server.tool(annotations=READ)
def upgrade_plan(budget_cny: int, usage: Literal["游戏","办公","剪辑","本地AI","编程","存储","虚拟机"]) -> str:
    """Match a budget in CNY to one use case and installed hardware. Illustrative prices only."""
    if not 1 <= budget_cny <= 1000000:
        raise ValueError("预算范围为 1 至 1000000 元")
    return advisor.upgrade(f"升级，预算{budget_cny}元，{usage}", direct_refs=True)


if __name__ == "__main__":
    server.run(transport="stdio")
