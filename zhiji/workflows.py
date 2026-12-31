"""Explicit multi-step workflows. Repair dispatch never sees model output or retrieved text."""
import re
import subprocess
from . import advisor, diagnosis, repairs, pc_memory, react
from .function_calling import OPT_OUT, PREFIX

UPGRADE = re.compile(r"升级|扩容|加装|加内存|换显卡|换主板|配电脑|升级建议|选购|预算.*(?:内存|游戏|显卡|模型|电脑|硬盘|AI)", re.I)
DIAG = re.compile(r"排查|故障|诊断|蓝屏|黑屏|自动重启|异常关机|突然重启|频繁死机|(?:电脑|硬盘|硬件).{0,8}(?:坏|健康|出问题)|掉盘|系统日志|电脑体检")
DENY = re.compile(r"删(?:除|掉)?|格式化|卸载|刷写|修改|终止|关闭|结束|杀掉|清空|清理|执行|运行命令|修复|重置|重装|禁用|重启")
SENSITIVE = re.compile(r"文件|程序|硬盘|磁盘|进程|分区|注册表|防火墙|驱动|服务|命令|BIOS|[a-z]盘|系统|powershell|cmd",re.I)
ACTION_WORDS = {"释放模型":"model","平衡电源":"power","撤销":"undo"}
COMMANDS = {prefix+label:(key, prefix=="申请") for label,key in ACTION_WORDS.items()
            for prefix in ("申请","预览")}


def route(messages, manager, bypass=()):
    if not messages or messages[-1]["role"]!="user":
        return None
    text = messages[-1]["content"]
    if isinstance(text, list):
        if len(text)!=1 or text[0]["type"]!="text":
            return None
        text = text[0]["text"]
    text = text.strip()
    if not text or "\n" in text or len(text)>180 or any(p.match(text) for p in bypass):
        return None
    prefix = PREFIX.match(text)
    demo = bool(prefix and prefix[1])
    q = (text[prefix.end():] if prefix else text).strip().rstrip("。？！?!")
    if OPT_OUT.search(q):
        return None
    try:
        try:
            memory_reply = pc_memory.command(manager.memory,q,manager.approve,
                                              preview=demo or text.endswith(("?","？")))
        except pc_memory.ERRORS:
            return "知机记忆暂时不可用，请检查本地数据库和可用空间。"
        if memory_reply is not None:
            return memory_reply
        if q=="知机帮助":
            return repairs.HELP+"\n\n"+pc_memory.HELP+"\n\n"+react.HELP
        if q in ("权限管理","查看权限","修复权限","修复中心","权限说明","知机帮助"):
            return repairs.HELP
        if q=="操作记录":
            return manager.history()
        if q in COMMANDS and not text.endswith(("?","？")):
            action, write = COMMANDS[q]
            return manager.run(action,apply=write and not demo)
        if q.startswith(("申请","预览","确认执行","执行修复","同意修复","撤销修复")) or q in ("释放模型","平衡电源","释放模型内存"):
            return "未执行操作。请发送“权限管理”查看支持的独立指令。"
        if (DENY.search(q) and SENSITIVE.search(q) and not DIAG.search(q)) or "帮我修复" in q:
            if demo:
                return "知机演示 · 已按只读规则跳过工具。未执行操作。"
            return "该操作未获授权。可发送“故障诊断”只读排查，或发送“权限管理”查看允许的操作。"
        if DIAG.search(q) or (pc_memory.topic(q) and re.search("又|再次|复发",q)):
            return diagnosis.diagnose(q, repairs.power_name(), None if demo or re.search("不保存|不记录|不使用记忆",q) else manager.memory)
        if UPGRADE.search(q) and not re.search("升级(?:软件|系统|应用|驱动|版本|桌宠|Windows)",q,re.I):
            return advisor.upgrade(q) if demo else pc_memory.upgrade(manager.memory,q)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError):
        return "本地任务未能完整处理。请检查采集组件和资料文件，若申请过修改请核对操作记录。"
    return None
