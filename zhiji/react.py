"""Lesson 10. Bounded read-only tool selection with one observation per turn."""
from dataclasses import dataclass
import re
from threading import Lock
from time import monotonic

from . import diagnosis, performance, repairs
from .function_calling import FAILURES, OPT_OUT, PREFIX, parse_call, schema

MAX_STEPS = 3
START_WINDOW = 45
BUSY = Lock()
HELP = """知机 · 智能排查（只读）
发送“智能排查：电脑现在很卡”或“智能排查：昨天突然蓝屏重启”。
千问按结果选择性能、系统事件、存储或电源，最多查三项。仅使用本条文字，不写入诊断记忆。"""
COMMAND = re.compile(r"^(?:智能排查|多步排查)[：:，,\s]*")
DECLINE = re.compile(r"不要|不得|禁止|不许|不用|无需|跳过|仅|只(?:查|检|看|读|想|用|需|讲|解释)|(?:别|不(?!足)|勿).{0,6}(?:查|采集|访问|读|看|测|调用|扫描|运行)")
WRITE = re.compile(r"清理|删除|删掉|格式化|卸载|修复|关掉|杀掉|结束进程|改注册表|执行|申请|修改|切换电源|释放模型|重置|重装|禁用|运行命令|关机吧|帮我重启")
POLICY = """你是只读排查调度器。每轮只能发起一个正式的工具调用或回复 DONE。禁止直接输出工具名。不要解释。每项只查一次。证据足够、问题不清或超出范围，回复 DONE。
当前卡慢先查实时负载；蓝屏、黑屏、掉盘、异常重启先查系统事件；空间不足先查存储；节能模式先查电源计划。
根据已有观测选择后续：磁盘反复繁忙或存储类事件 → 查存储；物理盘警告或异常 → 查系统事件；卡慢且负载未反复偏高 → 查电源计划；如有其他明确症状再补查相关项。不要凑步数。"""


@dataclass(frozen=True)
class Reading:
    evidence: str
    advice: str = ""
    urgent: bool = False


def load():
    data = performance.read_samples()
    if not isinstance(data, dict):
        return Reading("采样忙或失败，负载未知。", "稍后在卡顿时发送“性能体检”复测。")
    points = data["points"]
    last = points[-1]
    high = []
    missing = []
    for key, (threshold, label, _) in performance.RULES.items():
        values = [p[key] for p in points]
        if sum(v is not None and v >= threshold for v in values) >= 2:
            high.append(label)
        if None in values:
            missing.append(label)
    avg = sum(p["cpu"] for p in points) / len(points)
    status = "反复偏高：" + "、".join(high) if high else "已测项目未反复偏高"
    if missing:
        status += "，读数不全：" + "、".join(missing)
    return Reading(f'{data["seconds"]:.1f} 秒 CPU 均值 {avg:.1f}%，末次内存 {last["ram"]:.1f}%'
                   f'（可用 {last["free_gib"]:.2f} GiB）。{status}。',
                   performance.analyze(points))


def storage():
    data = diagnosis.probe("storage")
    disks = data.get("disks") or []
    volumes = data.get("volumes") or []
    health = "、".join({0:"正常", 1:"警告", 2:"异常"}.get(n, "未知") for n in disks)
    free = "、".join(f"{v} 盘剩 {g:.1f} GiB（已用 {u:.1f}%）" for v,g,u in volumes)
    danger = any(n in (1,2) for n in disks)
    advice = []
    low = [v + " 盘" for v,g,u in volumes if g < 10 or u >= 90]
    if low:
        advice.append("、".join(low) + "空间偏紧，核对安装目标和临时目录的空间需求。")
    if not disks or any(n not in (0,1,2) for n in disks):
        advice.append("物理盘状态不完整，建议用厂商工具复核。")
    if not volumes:
        advice.append("请在资源管理器核对目标分区可用空间。")
    return Reading(f"物理盘健康摘要：{health or '未读到'}。分区：{free or '未读到'}。",
                   "".join(advice), danger)


def events():
    data = diagnosis.probe("events").get("events")
    if data is None:
        return Reading("系统事件未读到，历史情况未知。", "请在事件查看器按故障时间核对系统日志。")
    counts = data["counts"]
    summary = "、".join(f"{k} ×{n}" for k,(n,_) in counts.items()) or "未命中所查类型"
    cap = "（仅检查最近 120 条候选）" if data["capped"] else ""
    advice = []
    if any(k.startswith(("磁盘","存储")) for k in counts):
        advice.append("对照事发时间核对设备和存储连接。")
    if "显示驱动 4101" in counts:
        advice.append("核对黑屏时间与显示驱动变更记录。")
    if "WHEA 硬件报告" in counts:
        advice.append("核对 WHEA 事件中的组件及严重程度。")
    if {"异常关机 41", "错误检查 1001"} & counts.keys():
        advice.append("记录停止代码，结合可靠性历史和转储文件核对原因。")
    return Reading(f"近 7 天{cap}：{summary}。", "".join(advice), "磁盘坏块事件 7" in counts)


def power():
    plan = repairs.power_name()
    return Reading("当前电源计划：" + plan + "。",
                   "若接电后仍卡顿，可单独发送“预览平衡电源”。" if plan == "节能" else "")


# Only these zero-argument functions are reachable. No repair manager or shell.
TOOLS = {
    "sample_load": ("实时负载", "采样三秒查当前卡慢、CPU、内存、GPU 和磁盘繁忙程度", load),
    "read_events": ("系统事件", "查近七天蓝屏、黑屏、重启、掉盘和硬件相关事件", events),
    "check_storage": ("存储检查", "查物理盘健康摘要和各分区可用容量", storage),
    "read_power": ("电源计划", "查当前电源模式，检查是否节能限速", power),
}


def render(steps, reason):
    lines = ["知机 · 智能排查（只读）"]
    tips = []
    for i, (name, reading) in enumerate(steps, 1):
        lines.append(f"{i}. {TOOLS[name][0]}｜{reading.evidence}")
        if reading.advice:
            tips.append(reading.advice)
    lines.append(f"停止原因｜{reason}")
    if any(r.urgent for _,r in steps):
        tips.insert(0, "优先备份重要文件，减少非必要写入，再核对具体设备并联系售后。")
    if any(name == "sample_load" for name,_ in steps):
        tips.append("千问本身也占资源。可等模型空闲卸载后用“性能体检”对照。")
    if not tips:
        tips.append("请补充事发时间、正在使用的软件和报错代码，有截图可另发“截图诊断”。")
    lines.extend(["下一步", *dict.fromkeys(tips), "仅列已查线索，不能确认或排除硬件损坏。未执行修复。"])
    return "\n".join(lines)


def run(question, infer):
    messages = [{"role":"system", "content":POLICY}, {"role":"user", "content":question}]
    remaining = dict(TOOLS)
    steps = []
    deadline = monotonic() + START_WINDOW
    reason = f"达到 {MAX_STEPS} 项检查上限。"
    for _ in range(MAX_STEPS):
        if monotonic() >= deadline:
            reason = "时间预算已用完。"
            break
        request = dict(messages=list(messages), temperature=0, max_tokens=80, tool_choice="auto",
                       parallel_tool_calls=False,
                       tools=[schema(k, v[1], {}) for k,v in remaining.items()])
        try:
            choice = infer(request)
        except FAILURES:
            reason = "本地千问不可用或繁忙，可稍后重试。"
            break
        try:
            action = parse_call(choice, remaining)
            if action is None:
                reason = "千问未选择更多检查。" if steps else "千问未选择检查，请具体描述症状。"
                if choice["message"]["content"].strip() != "DONE":
                    reason = "千问返回普通文字，未据此调用工具或生成结论。"
                break
            name, _ = action
            call = choice["message"]["tool_calls"][0]
        except FAILURES:
            reason = "模型响应无效、重复或超出权限，已拦截本轮。"
            break
        if monotonic() >= deadline:
            reason = "时间预算已用完，未启动下一项检查。"
            break
        _, _, collect = remaining.pop(name)
        try:
            reading = collect()
        except FAILURES:
            reading = Reading("读取失败，状态未知。", "稍后重试当前检查。")
        steps.append((name, reading))
        messages.extend([{"role":"assistant", "content":"", "tool_calls":[call]},
                         {"role":"tool", "tool_call_id":call["id"], "content":reading.evidence}])
    return render(steps, reason)


def handle(messages, infer):
    if not messages or messages[-1]["role"] != "user":
        return None
    raw = messages[-1]["content"]
    if isinstance(raw, list):
        if len(raw) != 1 or raw[0]["type"] != "text":
            return None
        raw = raw[0]["text"]
    text = PREFIX.sub("", raw.strip(), count=1)
    match = COMMAND.match(text)
    if not match:
        return None
    q = text[match.end():].strip().rstrip("。？！?!")
    if not q or q == "帮助" or len(raw) > 180 or len(raw.strip().splitlines()) != 1:
        return HELP
    if OPT_OUT.search(q) or DECLINE.search(q) or WRITE.search(q):
        return "本轮未读取或修改电脑。智能排查仅支持只读综合检查，若限定范围请单独查询对应项目。"
    if infer is None:
        return "智能排查需要本地千问。请重启桌宠千问服务，或发送“故障诊断”使用固定流程。"
    if not BUSY.acquire(False):
        return "已有智能排查正在进行，请稍后再试。"
    try:
        return run(q, infer)
    finally:
        BUSY.release()
