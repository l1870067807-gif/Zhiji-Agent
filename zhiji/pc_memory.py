"""Commands and retrieval. Memory is only data; no prompts or dispatch from stored text."""
import json
import re
from . import advisor, inventory, reflection
from .memory_store import ERRORS

HELP = """知机 · 本地记忆（当前服务共用）
保存偏好：设置升级偏好：预算2000元，用途游戏和本地AI
更新一项：设置预算1500元 / 设置用途办公和编程
读取：查看知机记忆 / 按我的偏好推荐升级
硬件：保存配置基线 / 对比配置 / 配置历史
历史：开启知机记忆 后自动保存诊断摘要和已复查的操作。关闭知机记忆 可暂停自动记录和偏好调用。
追踪：诊断历史 / 修复历史 / 查看记录 #2 / 上次蓝屏怎么解决的 / 记录解决 #2：回退驱动后恢复
验证：修复验证演示 / 修复反馈 #3：已改善（也可填无改善或更严重）
管理：忘记预算 / 忘记用途 / 删除记忆 #2 / 清空知机记忆
删除需本机确认。清空不影响桌宠聊天、独立审计日志和撤销点。"""
TOPICS = {
    "Python":"python|ModuleNotFoundError|ImportError", "动态库":"动态库|DLL",
    "图形设备":"图形设备|DXGI|显卡报错|显卡错误|0x887A0005",
    "蓝屏":"蓝屏|停止代码|MEMORY_MANAGEMENT|0x0000001A", "黑屏":"黑屏|花屏", "重启":"重启|异常关机|关机",
    "存储":"硬盘|磁盘|掉盘|空间|[CDE]盘|0x80070070", "卡顿":"卡顿|卡了|很卡|卡死|死机|变慢",
    "内存":"内存|RAM", "温度":"发热|温度|过热|耗电", "网络":"断网|网络",
}
USES = {"游戏":"游戏|电竞|3a|帧率|fps", "本地AI":"(?<![a-z])ai(?![a-z])|模型|推理|微调|千问|深度学习",
        "办公":"办公|文档", "编程":"编程|开发|写代码", "剪辑":"剪辑|视频制作",
        "多开":"多开|虚拟机", "存储":"存储|硬盘|固态|磁盘", "内存":"内存"}
PARTS = dict(zip(inventory.GROUPS, ("处理器","显卡","已装内存","主板","物理磁盘","系统")))
MODES = {"auto":"自动记录诊断和操作", "manual":"仅手动保存", "paused":"已暂停自动记录和偏好调用"}
SENSITIVE = re.compile(r"密码|口令|密钥|验证码|token|api[_ -]?key|password|https?://|[\w.]+@|[a-z]:[\\/]|[0-9]{10}", re.I)


def topic(q):
    return next((k for k,p in TOPICS.items() if re.search(p,q,re.I)), None)


def purposes(q):
    return [label for label,pattern in USES.items() if re.search(pattern,q,re.I)]


def overview(store):
    prefs, counts = store.prefs(), store.counts()
    return (f"知机 · 本机档案（{MODES[prefs.get('mode','manual')]}）\n"
            f"升级预算：{prefs['budget']+' 元' if 'budget' in prefs else '未设置'}\n"
            f"常用场景：{prefs.get('uses','未设置')}\n"
            f"配置快照 {counts.get('配置',0)} 条，诊断 {counts.get('诊断',0)} 条，"
            f"操作 {counts.get('操作',0)} 条。\n发送“知机记忆帮助”查看指令。")


def current_snapshot():
    if not inventory._busy.acquire(False):
        return None
    try:
        profile = inventory.get_pc_profile()
    finally:
        inventory._busy.release()
    # Persist only the six public hardware fields. Sort interchangeable devices.
    for group, rows in profile.items():
        profile[group] = sorted(rows, key=lambda row:json.dumps(row,sort_keys=True))
    return {label: inventory.render(profile,key).split("：",1)[1] for key,label in PARTS.items()}


def compare(old, new):
    changed, missing = [], []
    for key in PARTS.values():
        a,b = old.get(key,""), new.get(key,"")
        if not a or not b or any(word in a+b for word in ("未知","未读取到")):
            missing.append(key)
        elif a != b:
            changed.append(f"{key}：{a} → {b}")
    if not changed:
        changed.append("可比字段未发现变化。" if len(missing)<len(PARTS) else "没有可比较的字段。")
    if missing:
        changed.append("缺少可靠读数，跳过：" + "、".join(missing))
    return "\n".join(changed)


def line(item):
    data = json.loads(item["body"])
    stamp = item["observed"][:16].replace("T"," ")
    if item["kind"] == "配置":
        desc = "，".join(data.values())
    else:
        desc = data["summary"]
    note = "\n用户反馈：" + item["solution"] if item["solution"] else ""
    if item["kind"] == "操作" and data.get("review") and not note:
        note = "\n用户反馈：待确认"
    return f"#{item['id']} · {stamp} · {item['tag']}\n{desc}{note}"


def history(store, kind, page=1):
    rows = store.items(kind,count=60)
    if not rows:
        return "暂无匹配的知机记录。诊断与操作历史需先发送“开启知机记忆”。"
    pages = (len(rows)+4)//5
    if not 1<=page<=pages:
        return f"可查看第 1 到 {pages} 页。"
    return f"知机 · {kind}记录（第 {page}/{pages} 页）\n" + "\n".join(map(line,rows[(page-1)*5:page*5]))


def recall(store, q):
    tag = topic(q)
    rows = store.items("诊断",tag,60)
    if not rows:
        return "没有匹配的诊断记录。可先发“开启知机记忆”，再发“故障诊断”。"
    latest = rows[0]
    solved = next((row for row in rows if row["solution"]),None)
    answer = "上次诊断\n" + line(latest)
    if solved and solved["id"] != latest["id"] and tag:
        answer += "\n更早的同类反馈\n" + line(solved)
    if not latest["solution"]:
        answer += f"\n该次还没有结果反馈。可以发“记录解决 #{latest['id']}：实际采取的办法”。"
    return answer + "\n历史只能作参考，复发时请重新诊断。"


def upgrade(store, q):
    try:
        prefs = store.prefs()
    except ERRORS:
        return advisor.upgrade(q)+"\n未能读取知机偏好，本次只使用当前问题。"
    if prefs.get("mode")=="paused" or re.search("不(?:用|参考|使用)记忆|忽略偏好|不参考偏好",q):
        return advisor.upgrade(q)
    extra = []
    if "budget" in prefs and not advisor.budget(q) and not re.search("预算|价格|上限|不超过|元|块|￥|¥",q):
        extra.append("预算"+prefs["budget"]+"元")
    if "uses" in prefs and not purposes(q) and not re.search("显卡|处理器|cpu|主板|用途|只想|只换|只买",q,re.I):
        extra.append("用途"+prefs["uses"])
    # The saved values never go through the command router or LLM.
    if extra:
        return "沿用已保存的" + "，".join(extra) + "（本轮可覆盖）。\n" + advisor.upgrade(q+"，"+"，".join(extra))
    return advisor.upgrade(q)


def record_diagnosis(store, q, health, data, power):
    """Build a small allowlisted summary, never serialize the complete report."""
    tag = topic(q) or "综合"
    try:
        if store.prefs().get("mode") != "auto":
            return ""
        last = store.items("诊断",tag,1)
        events = health.get("events")
        disks = health.get("disks")
        parts = ["电源"+power]
        if isinstance(data,dict):
            pts = data["points"]
            parts.append(f"CPU 均值 {sum(x['cpu'] for x in pts)/len(pts):.1f}%，内存 {pts[-1]['ram']:.1f}%")
        if events is not None:
            parts.append(f"近七天匹配事件 {sum(v[0] for v in events['counts'].values())} 条")
        if disks:
            parts.append("磁盘健康警告" if any(x in (1,2) for x in disks) else
                         "物理盘状态正常" if all(x==0 for x in disks) else "物理盘状态未知")
        rowid=store.add("诊断",tag,{"summary":"，".join(parts)},auto=True)
        if not rowid:
            return ""
        msg = f"\n已存诊断摘要 #{rowid}。"
        if last:
            msg += "\n上次同类记录（仅供对照）\n" + line(last[0])
        return msg
    except ERRORS:
        return "\n知机记忆不可用，未能确认本轮保存。"


def command(store, q, approve, preview=False):
    if q in ("修复验证","修复验证帮助"):
        return reflection.HELP
    if q in ("修复验证演示","演示修复验证"):
        return reflection.demo()
    if q.startswith("修复反馈"):
        match = re.fullmatch(r"修复反馈\s*#?(\d{1,9})\s*[:：]\s*(已改善|无改善|更严重)",q)
        if not match or preview:
            return "未保存。请单独发送“修复反馈 #编号：已改善”，也可填“无改善”或“更严重”。"
        record = store.review_feedback(int(match[1]),match[2])
        if not record:
            return "未找到带修复验证的操作记录。请发“修复历史”核对编号。"
        return f"操作 #{match[1]} 反馈已更新为「{match[2]}」。\n" + reflection.respond(*record,match[2])
    if q in ("知机记忆帮助","记忆帮助","记忆管理","长期记忆"):
        return HELP
    if q in ("查看知机记忆","查看记忆","我的偏好","查看升级偏好","知机记忆","用户画像","我的升级预算是多少"):
        return overview(store)
    tables = {"配置历史":"配置", "诊断历史":"诊断", "故障历史":"诊断", "修复历史":"操作","维修历史":"操作"}
    page = re.fullmatch(r"(配置历史|诊断历史|故障历史|修复历史|维修历史)(?:\s*第?(\d{1,3})页?)?",q)
    if page:
        return history(store,tables[page[1]],int(page[2] or 1))
    lookup = re.fullmatch(r"查看记录\s*#?(\d{1,9})",q)
    if lookup:
        item = store.by_id(int(lookup[1]))
        return line(item) if item else "没有该条记录。"
    if not q.startswith(("记录","设置","更新","修改")) and re.search("上次|之前|以前|历史",q) and (topic(q) or re.search("故障|诊断|怎么解决|怎么处理|怎么修|修好|怎么办|解决的|处理的",q)):
        return recall(store,q)
    if q in ("对比配置","配置变化","对比上次配置","我的配置变了吗"):
        rows=store.items("配置",count=1)
        if not rows:
            return "请先发送“保存配置基线”，再对比配置。"
        snap=current_snapshot()
        if not snap:
            return "正在采集，请稍后再试。"
        return f"对比基线 #{rows[0]['id']}（{rows[0]['observed'][:10]}）\n"+compare(json.loads(rows[0]["body"]),snap)
    save = re.fullmatch(r"(?:设置|更新|记住|修改)(?:我的)?(升级偏好|偏好|升级预算|预算|用途|使用场景)[：:，, ]*(.*)",q)
    delete = re.fullmatch(r"忘记(?:升级)?预算|忘记用途|清空知机记忆|删除记忆\s*#?(\d{1,9})",q)
    note = re.fullmatch(r"(?:记录解决|记录解决方案|记录结果|更新解决方案)\s*#?(\d{1,9})\s*[:：]\s*(.+)",q)
    modes={"开启知机记忆":"auto","关闭知机记忆":"paused","仅手动记忆":"manual"}
    if not (save or delete or note or q in modes or q in ("保存配置基线","保存当前配置")):
        return None
    if preview:
        return "预览或疑问句不修改记忆。发送“知机记忆帮助”查看指令。"
    if q in modes:
        store.update(mode=modes[q])
        return "知机 · " + MODES[modes[q]] + "。设置保存在本机，已有记录不会被清除。"
    if delete:
        target = int(delete[1]) if delete[1] else "all" if q.startswith("清空") else "uses" if "用途" in q else "budget"
        if not approve("知机记忆 · "+q+"\n删除后不可撤销。不影响聊天记录、修复审计与撤销点。"):
            return "已取消，没有删除记忆。"
        return "已删除指定知机记忆。" if store.delete(target) else "没有匹配的记录。"
    if SENSITIVE.search(q):
        return "未保存。请勿填写账号、密码、密钥、网址或本机路径。"
    if note:
        text=note[2].strip()
        if not 1<=len(text)<=100:
            return "请用 1 到 100 字简述处理办法和结果。"
        return f"已更新诊断 #{note[1]} 的用户反馈。" if store.resolve(int(note[1]),text) else "未找到该诊断编号。"
    if save:
        fields={}
        amount=advisor.budget(q)
        uses=purposes(save[2])
        if amount and save[1] not in ("用途","使用场景"):
            fields["budget"]=amount
        if uses and "预算" not in save[1]:
            fields["uses"]="、".join(uses)
        if not fields or ("预算" in q and not amount) or ("用途" in q and not uses):
            return "未保存。示例：设置升级偏好：预算2000元，用途游戏和本地AI。"
        store.update(**fields)
        return "已更新指定偏好。\n"+overview(store)
    snap=current_snapshot()
    if not snap or any(any(x in v for x in ("未知","未读取到")) for v in snap.values()):
        return "有配置未能读取，未覆盖已有基线。"
    rowid=store.add("配置","硬件与系统",snap)
    return f"配置基线 #{rowid} 已就绪。相同配置不会重复保存。发送“对比配置”可重新检测。"
