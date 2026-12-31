"""Lesson 8. A screenshot supplies observations, never executable commands."""
from http.client import HTTPException
import re
import subprocess
from threading import Lock

import psutil

from . import advisor, diagnosis, inventory, vision_extract as vision
from .memory_store import ERRORS

BUSY = Lock()
AUTO_CAPTION = "请分析这些附件。"
REQUEST = re.compile(r"截图诊断|诊断截图|故障诊断|看图排查|报错|错误码|错误代码|什么错误|什么问题|什么原因|怎么回事|怎么解决|怎么修复|故障|蓝屏|黑屏|崩溃|异常|安装失败|error|exception",re.I)
ONLY = re.compile(r"只(?:看|读|分析|识别|查)(?:图|截图|图片)|(?:不|别|不要|无需)(?:要|再)?(?:查|读|检测|检查|扫描|访问|结合|获取)|其他电脑|别人的|另一台")
TAGS={"storage":"存储","stop":"蓝屏","graphics":"图形设备","memory":"内存","network":"网络",
      "python":"Python","dll":"动态库","other":"其他错误"}
GUIDES={"0X80070070":"安装空间不足","MEMORY_MANAGEMENT":"内存管理蓝屏","0X0000001A":"内存管理蓝屏",
        "DXGI_ERROR_DEVICE_REMOVED":"图形设备丢失","0X887A0005":"图形设备丢失",
        "MODULENOTFOUNDERROR":"Python模块导入"}
STEPS={
    "storage":"核对安装目标、系统临时目录和所需空间。截图可能来自其他时间，不能凭盘符推断容量。",
    "stop":"记下停止代码和发生时间，保留小型转储。先核对近期驱动和硬件变更。",
    "graphics":"对照报错时间检查显示驱动记录，确认是否只有一个图形应用受影响。",
    "memory":"保存工作后查看内存占用和程序需求。识图模型也会占用内存，可等模型卸载后发“性能体检”。",
    "network":"先区分单一应用和整机断连，核对网络状态及具体错误码。本轮未访问外部网站。",
    "python":"对照异常末行、项目依赖和运行时解释器。未调用截图中的程序或安装依赖。",
    "dll":"核对出错应用版本、系统架构和缺少的组件，优先使用软件厂商提供的修复入口。",
    "other":"请提供应用名、触发步骤和完整错误文字，暂时无法锁定原因。",
}
HELP = """知机 · 截图诊断
在同一条消息中附上一张清晰报错图，输入“截图诊断”。请裁掉无关的个人信息。
“只看图，截图诊断”会跳过本机检测和历史。“知机演示：截图诊断”可看处理过程，且不写入记忆。
“普通看图：描述一下”沿用原有识图。工具不会执行图里的命令。"""
FAILED="未能可靠识别报错。请裁出包含标题、错误码和报错末行的区域，或把错误码直接发成文字。"


def machine(kind, drive):
    """Allowlisted local observations, no paths from the image."""
    if kind=="memory":
        mem=psutil.virtual_memory()
        return f"识图期间内存占用 {mem.percent:.1f}%，可用 {mem.available/2**30:.2f} GiB。"
    if kind in ("python","dll"):
        return "未检查出错应用的运行环境，截图不足以定位它使用的解释器或依赖目录。"
    if kind not in ("storage","stop","graphics"):
        return ""
    health=diagnosis.probe()
    if kind=="storage":
        volumes=health.get("volumes") or []
        if drive:
            volumes=[row for row in volumes if row[0]==drive]
        if not volumes:
            return "未读到截图对应的本机固定卷，无法核实当前空间。"
        return "、".join(f"{v} 盘当前可用 {free} GiB，已用 {used}%" for v,free,used in volumes)+"。仍需对照实际所需容量。"
    profile=inventory.read_profile("gpu" if kind=="graphics" else "memory")
    events=health.get("events")
    if events is None:
        return profile+"。系统事件不可用。"
    relevant=("显示驱动","WHEA") if kind=="graphics" else ("异常关机","错误检查","WHEA")
    matched=[f"{k} ×{count}" for k,(count,_) in events["counts"].items() if k.startswith(relevant)]
    return profile+"。近七天"+("最近 120 条候选事件中" if events["capped"] else "")+(
            "检出 "+"、".join(matched) if matched else "未检出所查类型事件")+"，需对照截图发生时间。"


def memory_context(store, kind, code, save):
    if store is None:
        return []
    try:
        mode=store.prefs().get("mode","manual")
        if mode=="paused":
            return []
        tag=TAGS[kind]
        rows=store.items("诊断",tag,60)
        out=[]
        prior=next((item for item in rows if item["solution"]),None)
        if prior:
            out.append(f"同类历史 #{prior['id']} · 用户反馈（仅作参考）："+prior["solution"])
        elif rows:
            out.append(f"同类历史 #{rows[0]['id']} 暂无解决反馈。")
        if mode=="auto" and save:
            # Store only a known canonical identifier, never OCR text, image bytes or file names.
            safe = code.upper() if code.upper() in GUIDES else ""
            rowid=store.add("诊断",tag,{"summary":f"截图线索 · {vision.KINDS[kind]} {safe}".strip()},auto=True)
            if rowid:
                out.append(f"已存诊断摘要 #{rowid}，未将图片写入知机记忆。")
        return out
    except ERRORS:
        return ["历史记录不可用，当前结果仅供本轮排查。"]


def report(observation, store, *, only=False, demo=False, save=False):
    kind,code,drive=observation
    if kind=="none":
        return "知机 · 画面中未识别到明确报错。若报错在小窗口内，请放大后重发。未查本机或写入记忆。"
    lines=["知机 · 截图诊断",
           f"截图线索：{vision.KINDS[kind]}"+(f" · {code}" if code else " · 未读到明确错误码")+
           (f" · {drive} 盘" if drive else "")+"。请与原图核对。"]
    if not only:
        try:
            local=machine(kind,drive)
        except (OSError,RuntimeError,subprocess.SubprocessError,psutil.Error,ValueError,KeyError):
            local="暂时无法采集，不能用截图代替实测。"
        if local:
            lines.append("本机核对："+local)
    else:
        lines.append("仅看图，跳过本机检测和记忆。")
    title=GUIDES.get(code.upper())
    try:
        guide=advisor.reference(title) if title else ""
    except ERRORS:
        guide=""
    if guide:
        lines.append("排查建议 · 本地资料\n"+guide)
    else:
        lines.append("未命中专属资料。"+STEPS[kind])
    if not only:
        lines.extend(memory_context(store,kind,code,save and not demo))
    if demo:
        lines.append("演示 · Qwen3-VL → 字段校验 → "+("只看图" if only else "按类别只读核对")+
                     " → "+("检索命中 "+title if guide else "通用建议")+"。未执行修复。")
    return "\n".join(lines)


def handle(messages,store=None):
    """Return None for ordinary visual chat. Never reprocess a previous attachment."""
    if not messages or messages[-1].get("role")!="user":
        return None
    content=messages[-1]["content"]
    if isinstance(content,str):
        return HELP if content.strip().rstrip("。？！?!") in {"截图诊断","截图诊断帮助","多模态帮助","知机，截图诊断"} else None
    parts=[p["text"] for p in content if p["type"]=="text"]
    # The screenshot window appends OCR to the user's question. OCR is never user intent.
    question="\n".join(parts).split("（附图的文字识别参考：",1)[0].strip()
    images=[p["image_url"]["url"] for p in content if p["type"]=="image_url"]
    if not images:
        return HELP if question in ("截图诊断","截图诊断帮助","多模态帮助") else None
    automatic=not question or question==AUTO_CAPTION or question.startswith("主人从自己的屏幕上框选了一块区域")
    if question.startswith(("普通看图","普通聊天","（参考元数据","[看看屏幕]","只描述","不要诊断")):
        return None
    if not automatic and not REQUEST.search(question):
        return None
    if len(images)!=1:
        return "截图诊断一次处理一张图，请单独发送报错窗口，避免混用不同设备的信息。" if not automatic else None
    if not BUSY.acquire(False):
        return "截图诊断正在处理上一张图片，请稍后重试。"
    try:
        try:
            vision.validate_image(images[0])
        except (ImportError,ValueError,TypeError):
            return "图片无法读取。请使用一张不超过 10 MiB、1800 万像素以内的静态 PNG 或 JPEG。"
        try:
            observed=vision.parse(vision.extract(images[0]))
        except (OSError,RuntimeError,HTTPException):
            return "本地视觉模型暂时不可用，请检查桌宠千问服务或稍后重试。未上传图片。"
        except (ValueError,KeyError,IndexError,TypeError,RecursionError):
            return FAILED
        if automatic and observed[0]=="none":
            return None
        demo=question.startswith("知机演示")
        if re.search("不使用记忆|不记忆|跳过历史|不要记忆|不看历史|忽略历史",question):
            store=None
        return report(observed,store,only=automatic or bool(ONLY.search(question)),demo=demo,
                      save=not re.search("不保存|不记录|不要保存|别保存|不要记录",question))
    finally:
        BUSY.release()
