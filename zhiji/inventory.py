"""Step 1: one zero-argument, read-only tool. The model cannot supply code."""
import json
import sys
from pathlib import Path
import subprocess
from threading import Lock

SCRIPT = Path(__file__).with_name("collect.py")
GROUPS = ("cpu", "gpu", "memory", "board", "disks", "os")
UNKNOWN = "未读取到"
MEMORY_TYPES = {24: "DDR3", 26: "DDR4", 34: "DDR5", 30: "LPDDR4", 35: "LPDDR5"}
COMMANDS = {"查看本机配置", "知机，查看配置", "我的电脑配置是什么", "我的电脑是什么配置", "查看电脑配置"}
_busy = Lock()


def get_pc_profile():
    """Return six arrays of CIM records. Empty array = unavailable, never zero."""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=10, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    raw = json.loads(result.stdout.decode("utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("Unexpected inventory response")
    return {key: [row for row in raw[key] if isinstance(row, dict)]
            if isinstance(raw.get(key), list) else [] for key in GROUPS}


def _text(value):
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())[:120]
    if value.lower() in {"default string", "unknown", "to be filled by o.e.m.", "none"}:
        return ""
    return value


def _positive(value):
    # WMI returns uint64 capacities as decimal strings through COM.
    if isinstance(value, str) and value.isdecimal() and len(value) <= 20:
        value = int(value)
    return value if type(value) is int and value > 0 else None


def _memory(rows):
    if not rows:
        return UNKNOWN
    sizes = [_positive(r.get("Capacity")) for r in rows]
    total = f"{sum(sizes)/2**30:g} GiB" if all(sizes) else "总量未知"
    modules = []
    for row, size in zip(rows, sizes):
        kind = MEMORY_TYPES.get(_positive(row.get("SMBIOSMemoryType")), "")
        capacity = f"{size/2**30:g} GiB" if size else "容量未知"
        modules.append(f"{capacity} {kind}".strip())
    return f"{total}（{' + '.join(modules)}）"


def _cpu(row):
    name = _text(row.get("Name"))
    cores = _positive(row.get("NumberOfCores"))
    threads = _positive(row.get("NumberOfLogicalProcessors"))
    if cores and threads:
        return f"{name or UNKNOWN}，{cores} 核 {threads} 线程"
    return name


def _disk(row):
    name, size = _text(row.get("Model")), _positive(row.get("Size"))
    return f"{name or UNKNOWN}（约 {size/10**9:.0f} GB）" if size else name


def render(profile, component="all"):
    def describe(group, formatter):
        return "、".join(filter(None, map(formatter, profile[group]))) or UNKNOWN

    def board(row):
        return " ".join(filter(None, [_text(row.get("Manufacturer")), _text(row.get("Product"))]))

    def system(row):
        name, build = _text(row.get("Caption")), _text(row.get("BuildNumber"))
        return f"{name or UNKNOWN}（Build {build}）" if build else name

    fields = [
        ("处理器", describe("cpu", _cpu)),
        ("显卡", describe("gpu", lambda r: _text(r.get("Name")))),
        ("已装内存", _memory(profile["memory"])),
        ("主板", describe("board", board)),
        ("物理磁盘", describe("disks", _disk)),
        ("系统", describe("os", system)),
    ]
    if component != "all":
        key, value = fields[GROUPS.index(component)]
        return f"{key}：{value}"
    if all(value == UNKNOWN for _, value in fields):
        return "知机暂时无法读取配置。请检查 Windows WMI 服务后重试。"
    return "知机 · 本机配置（Windows WMI 实时读取）\n" + "\n".join(
        f"{key}：{value}" for key, value in fields)


def try_inventory(messages):
    """None means fall through to normal chat. Never scan history for commands."""
    if not messages or messages[-1]["role"] != "user":
        return None
    text = messages[-1]["content"]
    if isinstance(text, list):
        if len(text) != 1 or text[0]["type"] != "text":
            return None
        text = text[0]["text"]
    if text.strip().rstrip("。?!？！") not in COMMANDS:
        return None
    return read_profile()


def read_profile(component="all"):
    """Share the same WMI lock and error handling with model-selected queries."""
    if not _busy.acquire(blocking=False):
        return "知机正在读取配置，请稍后重试。"
    try:
        return render(get_pc_profile(), component)
    except subprocess.TimeoutExpired:
        return "知机读取配置超时（10 秒），请稍后重试。"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return "知机暂时无法读取配置，请检查 Python 的 comtypes 组件和 Windows WMI 服务。"
    finally:
        _busy.release()


if __name__ == "__main__":
    print(try_inventory([{"role": "user", "content": "查看本机配置"}]))
