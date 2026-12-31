"""Read-only multi-step diagnosis. Evidence first, no autonomous writes."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
from . import performance, advisor

_busy = Lock()


def probe(section="all"):
    if section not in ("all", "events", "storage"):
        raise ValueError("unknown health probe")
    try:
        output = subprocess.check_output([sys.executable,"-I","-B","-X","utf8",
            str(Path(__file__).with_name("health_probe.py")), section], timeout=10,
            stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(output)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def explain(question, health, data, power):
    lines = ["知机 · 故障排查（只读）"]
    next_steps = []
    disks = health.get("disks")
    statuses = {0:"正常",1:"警告",2:"异常",5:"未知"}
    lines.append("物理盘健康摘要：" + ("、".join(statuses.get(n,"未知") for n in disks) if disks else "未读到"))
    danger = any(n in (1,2) for n in disks or [])
    volumes = health.get("volumes") or []
    lines.append("可用容量：" + ("、".join(f"{v} 盘 {free} GiB" for v,free,_ in volumes) or "未读到"))
    for v,free,used in volumes:
        if used >= 90 or free < 10:
            next_steps.append(f"{v} 盘已用 {used}%，先检查大文件和应用缓存，确认用途后再腾空间。")
    events = health.get("events")
    counts = events["counts"] if events else {}
    if events is None:
        lines.append("系统事件未读到，无法排除历史故障。")
    else:
        desc = "、".join(f"{name} ×{count}（最近 {when} UTC）" for name,(count,when) in counts.items())
        lines.append("近 7 天系统事件：" + (desc or "未发现所查类型") + ("。仅检查最近 120 条候选。" if events["capped"] else ""))
    storage = any(k.startswith(("磁盘","存储")) for k in counts)
    if danger or storage or re.search("磁盘|硬盘|掉盘",question):
        next_steps.append(advisor.reference("磁盘异常") or "先备份文件，结合厂商工具复核。")
    if danger or "磁盘坏块事件 7" in counts:
        next_steps.insert(0, "优先备份：存储健康或历史事件有风险，减少非必要写入，核对具体设备后联系售后。")
    if "WHEA 硬件报告" in counts:
        next_steps.append("核对 WHEA 事件的组件和严重程度，再结合厂商检测，不能据此锁定损坏部件。")
    if "显示驱动 4101" in counts or "黑屏" in question:
        next_steps.append("对照黑屏时间检查显示驱动事件及最近驱动变更，先排除线缆和外接屏因素。")
    if "异常关机 41" in counts or "错误检查 1001" in counts or re.search("蓝屏|重启|关机",question):
        next_steps.append("对照事发时间查看可靠性历史记录，保留停止代码和小型转储。" + (advisor.reference("异常重启") or "核对系统日志。"))
    lines.append("当前电源计划：" + power)
    if power == "节能":
        next_steps.append("若接电后仍受性能限制，可先发送“预览平衡电源”。")
    elif power == "高性能" and re.search("耗电|发热|续航",question):
        next_steps.append("若更关注能耗，可发送“预览平衡电源”。这不能代替散热检查。")
    if isinstance(data,dict):
        pts = data["points"]
        p = pts[-1]
        lines.append(f"{data['seconds']:.1f} 秒 CPU 均值 {sum(x['cpu'] for x in pts)/len(pts):.1f}%，内存 {p['ram']:.1f}%，可用 {p['free_gib']:.2f} GiB。")
        next_steps.append(performance.analyze(pts))
        if any("llama-server" in label for _,label in data["rss_top"]):
            next_steps.append("本地推理进程进入内存前三。可发“预览释放模型”，释放后用“性能体检”复测。")
    else:
        lines.append("实时采样未完成，稍后可发送“性能体检”。")
    return "\n".join([*lines,"建议顺序",*next_steps,"本次只排查线索，不能确认或排除硬件损坏。"])


def diagnose(question, power, store=None):
    if not _busy.acquire(False):
        return "正在诊断，请稍后再试。"
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(probe)
            data = performance.read_samples()
            health = future.result()
            report = explain(question, health, data, power)
            if store is not None:
                from .pc_memory import record_diagnosis
                report += record_diagnosis(store, question, health, data, power)
            return report
    finally:
        _busy.release()
