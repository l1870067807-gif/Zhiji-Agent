"""Lesson 3: evidence-based summaries. No model needed to evaluate samples."""
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock

WORKER = Path(__file__).with_name("perf_sample.py")
BUSY = Lock()
SHORTCUTS = {"查看实时性能", "性能体检", "知机，性能体检"}
# Teaching heuristics, not manufacturer thresholds or failure diagnoses.
RULES = {
    "cpu": (85, "整机 CPU", "对照 CPU 排名，复查同一进程是否持续靠前"),
    "core": (95, "最忙逻辑核", "检查前台程序是否受单线程限制"),
    "ram": (85, "内存", "保存工作后减少闲置应用，再看可用内存是否回升"),
    "gpu": (90, "最忙 GPU 引擎", "降低图形负载后对比卡顿是否缓解"),
    "disk": (90, "最忙物理盘", "对照任务管理器，检查是否正在更新或大量读写"),
}


def analyze(points):
    warnings, spikes, missing = [], [], []
    for key, (threshold, label, advice) in RULES.items():
        hits = sum(row[key] is not None and row[key] >= threshold for row in points)
        if any(row[key] is None for row in points):
            missing.append(label)
        if hits >= 2:
            warnings.append(f"{label} 有 {hits}/3 次达到 {threshold}% 提示线，{advice}。")
        elif hits == 1:
            spikes.append(label)
    if not warnings:
        warnings.append("已测项目未见反复高负载。若仍卡顿，请在卡顿发生时再次采样。")
    if spikes:
        warnings.append("仅一次偏高：" + "、".join(spikes) + "，先复测。")
    if missing:
        warnings.append("部分读数缺失：" + "、".join(missing) + "，不能判断缺失时段。")
    return "\n".join(warnings)


def _percent(value):
    return f"{value:.1f}%" if value is not None else "未读到"


def _top(items, unit):
    return "、".join(f"{label} {v:.1f}{unit}" for v, label in items) or "无可列出的样本"


def render(data):
    pts = data["points"]
    avg = sum(p["cpu"] for p in pts) / len(pts)
    peak = max(p["core"] for p in pts)
    last = pts[-1]

    def series(key):
        return " → ".join(_percent(p[key]) for p in pts)

    io = ("未读到" if data["read"] is None or data["write"] is None else
          f"读 {data['read']:.2f}、写 {data['write']:.2f} MiB/s")
    lines = [
        f"知机 · 性能体检（截至 {data['end']}，采样 {data['seconds']:.1f} 秒）",
        f"CPU 均值 {avg:.1f}%，最忙逻辑核峰值 {peak:.1f}%",
        f"内存 {last['ram']:.1f}%，可用 {last['free_gib']:.2f} GiB",
        f"最忙 GPU 引擎：{series('gpu')}",
        f"最忙物理盘：{series('disk')}",
        f"全部磁盘平均速度：{io}",
        f"CPU 排名（占整机）：{_top(data['cpu_top'], '%')}",
        f"内存排名（工作集）：{_top(data['rss_top'], ' MiB')}",
    ]
    if data["skipped"]:
        lines.append(f"有 {data['skipped']} 次进程读取失败或进程已退出，排名仅含可读样本。")
    lines += ["排查建议", analyze(pts), "短时采样只能提供线索，无法确认硬件损坏。"]
    return "\n".join(lines)


def read_samples():
    if not BUSY.acquire(blocking=False):
        return "知机正在采样，请稍后再试。"
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(WORKER)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=12, check=True,
        )
        return json.loads(completed.stdout)
    except subprocess.TimeoutExpired:
        return "知机采样超时（12 秒），本次没有足够数据，请稍后再试。"
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, IndexError):
        return "知机暂时无法采样，请检查桌宠 Python 环境和 psutil 组件。"
    finally:
        BUSY.release()


def get_performance():
    data = read_samples()
    return data if isinstance(data, str) else render(data)


if __name__ == "__main__":
    print(get_performance())
