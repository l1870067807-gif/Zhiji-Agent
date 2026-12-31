"""Windows storage and System events. Do not emit paths, event messages or device IDs."""
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET
import psutil

SYSTEM32 = Path(os.environ["SystemRoot"]) / "System32"
EVENTS = {
    ("microsoft-windows-kernel-power", 41):"异常关机 41",
    ("microsoft-windows-wer-systemerrorreporting", 1001):"错误检查 1001",
    ("disk", 7):"磁盘坏块事件 7",
    ("disk", 51):"磁盘 I/O 51",
    ("disk", 153):"磁盘重试 153",
    ("disk", 157):"磁盘移除 157",
    ("display", 4101):"显示驱动 4101",
}


def event_summary(xml):
    counts = {}
    events = ET.fromstring(xml)
    for event in events:
        system = event.find("{*}System")
        if system is None:
            continue
        provider = system.find("{*}Provider")
        if provider is None:
            continue
        name = provider.get("Name","").lower()
        code = int(system.findtext("{*}EventID","0"))
        label = EVENTS.get((name,code))
        if name == "microsoft-windows-whea-logger":
            label = "WHEA 硬件报告"
        if name in ("stornvme","storahci","iastora","iastorac","storport") and code == 129:
            label = "存储重置 129"
        if label:
            timestamp = system.find("{*}TimeCreated")
            when = timestamp.get("SystemTime","")[:16].replace("T"," ") if timestamp is not None else ""
            row = counts.setdefault(label, [0, when])
            row[0] += 1
    return {"counts":counts, "capped":len(events)>=120}


def events():
    criteria = " or ".join(f"EventID={i}" for i in (41,1001,7,51,153,157,129,4101))
    query = f"*[System[TimeCreated[timediff(@SystemTime) <= 604800000] and ({criteria} or Provider[@Name='Microsoft-Windows-WHEA-Logger'])]]"
    raw = subprocess.check_output([str(SYSTEM32/"wevtutil.exe"),"qe","System","/q:"+query,
        "/c:120","/rd:true","/f:xml","/e:Events"], stderr=subprocess.DEVNULL,
        timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
    return event_summary(raw)


def disks():
    from comtypes.client import CreateObject
    locator = CreateObject("WbemScripting.SWbemLocator", dynamic=True)
    svc = locator.ConnectServer(".",r"root\Microsoft\Windows\Storage")
    return [row.Properties_.Item("HealthStatus").Value for row in
            svc.ExecQuery("SELECT HealthStatus FROM MSFT_PhysicalDisk")]


def volumes():
    result = []
    for part in psutil.disk_partitions():
        if "fixed" not in part.opts or len(part.mountpoint)!=3:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
            result.append([part.mountpoint[0],round(u.free/2**30,1),u.percent])
        except OSError:
            continue
    return result


def collect(section):
    report = {}
    groups = {"all": (events, disks, volumes), "events": (events,), "storage": (disks, volumes)}
    for func in groups[section]:
        try:
            report[func.__name__] = func()
        except Exception:
            report[func.__name__] = None
    return report


if __name__ == "__main__":
    print(json.dumps(collect(sys.argv[1] if len(sys.argv) > 1 else "all")))
