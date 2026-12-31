"""Lesson 11. Compare two short aggregate windows without waking Qwen."""
from dataclasses import dataclass
from math import isfinite
from statistics import median

import psutil

# Teaching heuristics for the three short observations, not statistical tests.
MIN_GAIN = 0.25  # GiB
CPU_DRIFT = 15  # percentage points
HELP = """知机 · 修复验证
先发“修复验证演示”查看模拟对照，不改电脑。实际操作仍需单独申请并在本机确认。
确认后，执行前后各采集 3 次整机 CPU 和可用内存，约多用 3 秒。复查目标状态后，对比读数并给出下一步。
已开启自动记忆时，发“修复历史”查编号。例如发“修复反馈 #3：已改善”，也可填“无改善”或“更严重”。体感反馈只更新对应操作记录，不触发修复或撤销。"""


@dataclass(frozen=True)
class Window:
    free: tuple
    cpu: tuple

    def __post_init__(self):
        if (len(self.free) != 3 or len(self.cpu) != 3
                or any(not isfinite(v) or v < 0 for v in self.free)
                or any(not isfinite(v) or not 0 <= v <= 100 for v in self.cpu)):
            raise ValueError("invalid sample window")


def sample():
    cpu, free = [], []
    for _ in range(3):
        cpu.append(psutil.cpu_percent(interval=0.5))
        free.append(psutil.virtual_memory().available / 2**30)
    return Window(tuple(free), tuple(cpu))


def capture(sampler):
    # A telemetry failure must not invalidate an already confirmed action.
    try:
        window = sampler()
        return window if isinstance(window, Window) else None
    except (OSError, psutil.Error, ArithmeticError, TypeError, ValueError, RuntimeError):
        return None


@dataclass(frozen=True)
class Review:
    code: str
    summary: str
    advice: str


def compare(action, undo, before, after, stable=True):
    """Only called after immediate state readback succeeded."""
    if not stable:
        return Review("changed", "复测结束时无法确认目标仍生效，跳过效果判断。",
                      "先核对当前状态和操作记录，请勿重复申请。")
    if before is None or after is None:
        missing = "、".join(t for t,w in (("操作前",before), ("操作后",after)) if w is None)
        return Review("missing", missing + "采样不完整，无法比较。",
                      "可以发“性能体检”查看当前负载，单次读数无法补回过去的基线。")

    a,b = median(before.free),median(after.free)
    x,y = median(before.cpu),median(after.cpu)
    delta = b - a
    readings = (f"可用内存 {a:.2f} → {b:.2f} GiB（{delta:+.2f} GiB），"
                f"CPU {x:.1f}% → {y:.1f}%（{y-x:+.1f} 个百分点）。")
    if undo:
        return Review("undo", readings + "已恢复原状态。", "请在原场景复测，确认使用体验是否恢复。")
    if action == "power":
        return Review("power", readings + "只确认电源计划已切换，未测功耗或帧率。",
                      "在相同供电条件下复现原任务，对比完成时间或帧率。若体验变差，可发“预览撤销”。")
    if action != "model":
        raise ValueError("unknown action")

    noisy = (abs(y-x) >= CPU_DRIFT or any(max(w.cpu)-min(w.cpu) >= CPU_DRIFT
             or max(w.free)-min(w.free) >= MIN_GAIN for w in (before,after)))
    if noisy:
        return Review("noisy", readings + "窗口内波动或负载变化较大，暂不判断效果。",
                      "保持相同应用和任务，负载稳定后发“性能体检”核对。")
    if delta >= MIN_GAIN:
        return Review("gain", readings + "短时可用内存增加，尚不能确认卡顿已解决。",
                      "回到原来卡顿的应用复测。普通千问对话可能重新加载模型。")
    if delta <= -MIN_GAIN:
        return Review("loss", readings + "短时可用内存反而减少，不能据此归因。",
                      "先发“性能体检”查看内存排名，检查其他应用是否正在加载。")
    return Review("flat", readings + "未见明显内存增量。",
                  "先发“性能体检”核对资源瓶颈，避免重复释放模型。")


def report(review):
    return "修复验证｜" + review.summary + "\n下一步｜" + review.advice


def demo():
    base = Window((3.96,4.0,4.01), (10,11,12))
    more = Window((5.98,6.0,6.01), (11,12,13))
    busy = Window((5.98,6.0,6.01), (48,53,54))
    cases = [("A · 释放模型", "model", more),
             ("B · 释放模型，同时负载变化", "model", busy),
             ("C · 切换平衡电源", "power", more)]
    lines = ["知机 · 修复验证演示（全部为模拟数据，未读取或修改电脑）",
             "假设三次操作均已通过状态复查。每项取前后各 3 次读数的中位数。"]
    for title,action,after in cases:
        lines.append(title + "\n" + report(compare(action,False,base,after)))
    return "\n\n".join(lines)


def respond(tag, code, feedback):
    if feedback == "更严重":
        return "先保存工作，核对最近操作。如需恢复，请发“预览撤销”核对目标，历史编号不能指定撤销。"
    if feedback == "已改善":
        return "已记录本次体感改善，建议在相同任务下观察是否复发。"
    if tag == "释放模型" and code == "gain":
        return "可用内存增加但体感未改善。请在问题出现时发“性能体检”，关注 CPU、GPU 和磁盘负载。"
    if tag == "平衡电源":
        return "请核对供电条件、帧率和任务耗时，再判断电源计划是否适合。"
    return "请在问题出现时发“性能体检”，保留报错和事发时间，避免重复操作。"
