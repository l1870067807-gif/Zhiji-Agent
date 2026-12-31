"""L2 is never an LLM tool. Only the local approval child can permit a single operation."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
import time
from .memory_store import Store, ERRORS
from . import reflection

BASE = Path(__file__).parent
POWERCFG = Path(os.environ["SystemRoot"])/"System32/powercfg.exe"
BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
PLANS = {BALANCED:"平衡", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c":"高性能",
         "a1841308-3541-4fab-bc81-f71556f20b4a":"节能"}
MODES = {"text":"文字模型", "vision":"视觉模型", "off":"未加载"}
ACTIONS = {"power":"平衡电源", "model":"释放模型"}
GUID = re.compile(rb"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}")
HELP = """知机 · 权限管理
L0 查看本机配置，L1 升级建议、性能体检、故障诊断，均只读。
L2 支持平衡电源、释放模型。先发“预览平衡电源”或“预览释放模型”，再单独发“申请平衡电源”或“申请释放模型”。本机窗口 30 秒内单次确认，默认取消。
发“预览撤销”或“申请撤销”可恢复最近一次可撤销操作。发“操作记录”查看最近记录。
操作前后会自动对比负载，发送“修复验证演示”查看模拟结果。
L3 不执行删文件、终止其他进程、改注册表、驱动或任意命令。聊天文字不能代替本机确认。"""


def active_plan():
    out = subprocess.check_output([str(POWERCFG),"/getactivescheme"],timeout=4,stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,stderr=subprocess.DEVNULL)
    match = GUID.search(out)
    return match[0].decode().lower() if match else "unknown"


def power_name():
    try:
        return PLANS.get(active_plan(), "自定义或未知")
    except (OSError, subprocess.SubprocessError):
        return "未读到"


def confirm(description):
    start = time.monotonic()
    try:
        result = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(BASE/"approve.py")],
            input=description.encode("utf8"),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            timeout=35,creationflags=subprocess.CREATE_NO_WINDOW)
        return (result.returncode == 0 and result.stdout == b"APPROVED"
                and time.monotonic()-start <= 35)
    except (OSError,subprocess.SubprocessError):
        return False


class Host:
    sample = staticmethod(reflection.sample)

    def __init__(self, engine, guard):
        self.engine, self.guard = engine, guard

    @contextmanager
    def exclusive(self, action):
        if action == "power":
            yield
            return
        if self.engine is None or self.guard is None or not self.guard.acquire(False):
            raise RuntimeError("model unavailable or busy")
        try:
            yield
        finally:
            self.guard.release()

    def read(self, action):
        if action == "power":
            return active_plan()
        if action != "model":
            raise ValueError("unsupported")
        proc = self.engine.proc
        return self.engine.mode if proc and proc.poll() is None else "off"

    def identity(self, action):
        return id(self.engine.proc) if action == "model" else None

    def change(self, action, target):
        if action == "power" and target in PLANS:
            subprocess.run([str(POWERCFG),"/setactive",target],check=True,timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif action == "model" and target in MODES:
            if target == "off":
                self.engine.stop()
            else:
                self.engine.ensure(target)
                self.engine.touched = time.monotonic()
        else:
            raise ValueError("unsupported action")


class Repairs:
    def __init__(self, host, folder=BASE/"state", approve=confirm):
        self.host, self.folder, self.approve = host, Path(folder), approve
        self.lock = Lock()
        self.log = self.folder/"operations.jsonl"
        self.snapshot = self.folder/"last.json"
        self.memory = Store(self.folder)

    def audit(self, action, outcome):
        self.folder.mkdir(exist_ok=True)
        with self.log.open("a", encoding="utf8") as file:
            file.write(json.dumps([datetime.now().isoformat(timespec="seconds"),action,outcome],
                                  ensure_ascii=False)+"\n")

    def history(self):
        if not self.log.is_file():
            return "暂无操作记录。"
        rows = self.log.read_text(encoding="utf8").splitlines()[-6:]
        return "知机 · 最近操作\n" + "\n".join("  ".join(json.loads(line)) for line in rows)

    def save(self, record):
        temp = self.snapshot.with_suffix(".tmp")
        temp.write_text(json.dumps(record),encoding="utf8")
        temp.replace(self.snapshot)

    def run(self, action, apply=False):
        if not self.lock.acquire(False):
            return "已有操作正在等待处理，不接受重复申请。"
        try:
            return self._run(action, apply)
        except (ValueError, OSError, subprocess.SubprocessError, RuntimeError, KeyError, TypeError):
            return "操作未完成。请检查权限、模型是否空闲和操作记录，并核对当前状态。"
        finally:
            self.lock.release()

    def _run(self, action, apply):
        undo = action == "undo"
        if undo:
            if not self.snapshot.exists():
                return "没有可撤销的操作。"
            prior = json.loads(self.snapshot.read_text(encoding="utf8"))
            if not prior:
                return "没有可撤销的操作。"
            action = prior["action"]
        if action not in ACTIONS:
            return "操作不在允许列表。"
        names = PLANS if action == "power" else MODES
        default = BALANCED if action == "power" else "off"
        with self.host.exclusive(action):
            before = self.host.read(action)
            identity = self.host.identity(action)
        if before not in names:
            return "无法可靠识别原状态，不执行修改。"
        if undo and (before != default or prior["after"] != default or prior["before"] not in names):
            return "状态已变化或备份无效，停止撤销，避免覆盖新的设置。"
        after = prior["before"] if undo else default
        if before == after:
            return f"当前已是「{names[before]}」，无需操作。"
        label = ("撤销" if undo else "") + ACTIONS[action]
        note = ("只切换已有计划，不修改计划内容。功耗、续航和性能可能变化。" if action == "power" else
                "仅操作知机自己的空闲推理进程。模型文件保留，再次加载会占用内存并耗时。")
        preview = (f"{label} · L2\n{names[before]} → {names[after]}\n{note}\n将复查目标状态并在本机记录结果。"
                   "\n操作前后各采 3 次整机 CPU 和可用内存，约多用 3 秒。开启自动记忆时保存对比摘要。")
        if not undo:
            preview += "\n仅保留最近一次操作的撤销点。"
        if not apply:
            return preview + "\n未执行。需要时单独发送“申请" + ("撤销" if undo else label) + "”。"
        self.audit(label,"等待确认")
        if not self.approve(preview):
            self.audit(label,"已取消或超时")
            return "未获得本机确认，已取消。"
        with self.host.exclusive(action):
            if self.host.read(action) != before or self.host.identity(action) != identity:
                self.audit(label,"状态已变化")
                return "确认期间状态已改变，未执行。"
            baseline = reflection.capture(self.host.sample)
            if self.host.read(action) != before or self.host.identity(action) != identity:
                self.audit(label,"采样时状态已变化")
                return "基线采样期间状态已改变，未执行。"
            self.audit(label,"已确认，准备执行")
            if not undo:
                self.save(dict(action=action,before=before,after=after))
            try:
                self.host.change(action,after)
                if self.host.read(action) != after:
                    raise RuntimeError("verification failed")
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
                restored = False
                try:
                    now = self.host.read(action)
                    if now == after:
                        self.host.change(action,before)
                    restored = self.host.read(action) == before
                except (OSError,subprocess.SubprocessError,RuntimeError,ValueError):
                    pass
                outcome = "操作失败，已核实原状态" if restored else "操作失败，无法核实恢复结果，请手动检查"
                self.audit(label,outcome)
                return outcome
            if undo:
                self.save({})
            self.audit(label,"复查通过")
            # Post-measurement is outside the rollback block. Never retry a change for missing evidence.
            observed = reflection.capture(self.host.sample)
            try:
                stable = self.host.read(action) == after
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
                stable = False
        review = reflection.compare(action, undo, baseline, observed, stable)
        transition = f"{names[before]} → {names[after]}"
        result = f"{label}已执行并复查：{transition}。\n" + reflection.report(review)
        if not stable:
            try:
                self.audit(label,"复测结束时无法确认目标仍生效")
            except OSError:
                result += "\n无法追加复测状态到操作记录。"
        if not undo and stable:
            result += "\n需要恢复时，可先发“预览撤销”。"
        try:
            rowid = self.memory.add("操作",label,{"summary":f"{transition}，已复查目标状态。{review.summary}",
                                              "review":review.code},auto=True)
        except ERRORS:
            return result + "\n未能确认写入知机记忆，请查看操作记录。"
        if rowid:
            result += f"\n已存操作 #{rowid}。复测后可发“修复反馈 #{rowid}：已改善”，也可填“无改善”或“更严重”。"
        return result
