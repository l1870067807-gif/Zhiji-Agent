"""Desktop client. Only talk to the local gateway. Never retry a submitted command."""
import base64
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from .vision_extract import MAX_BYTES, validate_image

ROOT = Path(__file__).resolve().parents[1]
SYSTEM = ("你是知机，本地电脑助手。用简洁中文回答。只有程序返回的检测数据能代表本机。"
          "不能声称已经执行操作。需要实测时请提示用户使用智能排查、性能体检或查看本机配置。"
          "变更只能由用户在修复中心申请并本机确认。不要提供破坏系统的命令。")


def request(port, body=None, timeout=2):
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        if body is None:
            conn.request("GET", "/health")
        else:
            conn.request("POST", "/v1/chat/completions", json.dumps(body,ensure_ascii=False).encode(),
                         {"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"本地服务返回 {response.status}。如已申请操作，请先核对操作记录。")
        return json.load(response)
    finally:
        conn.close()


def ready():
    try:
        gateway = request(18185)
        local = request(18183)
        return (gateway.get("service") == "pet-rag" and local.get("service") == "pet-local"
                and local.get("pid") == gateway.get("pid") and bool(local.get("pid")))
    except (OSError,HTTPException,ValueError,RuntimeError,AttributeError):
        return False


def connect():
    if ready():
        return True
    python = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(python),"-I","-B",str(ROOT/"pet_bridge.py")],cwd=ROOT,
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(24):
        time.sleep(0.5)
        if ready():
            return True
    raise RuntimeError("无法连接本机 18183 / 18185 服务。请检查端口和桌宠千问是否可用。")


def content(question, image=None):
    if not image:
        return question
    p = Path(image)
    kind = p.suffix.lower().lstrip(".")
    if kind not in ("png","jpg","jpeg","bmp","webp","gif"):
        raise ValueError("请使用静态截图")
    with p.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data)>MAX_BYTES:
        raise ValueError("截图超过 10 MiB")
    url = f"data:image/{kind};base64,"+base64.b64encode(data).decode("ascii")
    validate_image(url)
    return [{"type":"text","text":"截图诊断 "+question},
            {"type":"image_url","image_url":{"url":url}}]


def ask(question, image=None, history=()):
    message = content(question,image)
    connect()
    messages = [{"role":"system","content":SYSTEM}]
    if not image:
        messages.extend(history[-6:])
    messages.append({"role":"user","content":message})
    result = request(18185,{"model":"qwen-pet","messages":messages,
                            "temperature":0.2,"max_tokens":1100,"stream":False},timeout=200)
    return result["choices"][0]["message"]["content"]


def route(page, text, previous=""):
    """Short, visible task prompts. Only merge upgrade slots, never historical commands."""
    q = text.strip()
    if not q:
        return ""
    if page=="智能排查" and not q.startswith(("智能排查","多步排查","性能体检","故障诊断","截图诊断")):
        q = "智能排查：" + q
    elif page=="升级顾问":
        if re.fullmatch(r"\d{1,6}(?:\.\d+)?[kK千万元]?|[零一二两三四五六七八九十百千万]+元?",q):
            q = "预算"+q
        if previous and not re.search(r"不要|不用|不查|重新|取消|申请|预览|修复|设置|删除|忘记|记忆",q):
            q = q+"，"+previous
        q = "升级建议，"+q
    elif page=="知识库" and not q.startswith(("知识库","查知识库","/kb")):
        q = "查知识库："+q
    elif (page=="工作台" and re.search(r"卡顿|很卡|好卡|特别慢|变慢|死机|掉帧|突然蓝屏|突然黑屏",q)
          and not re.search(r"演示|智能排查|多步排查|故障诊断|上次|之前|历史|记忆|申请|反馈|记录|升级|知识库|普通聊天|什么是|解释|不查|别查|不要",q)):
        q = "智能排查："+q
    return q
