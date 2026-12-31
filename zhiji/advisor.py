"""Offline references and budget planning. No LLM-generated prices or commands."""
import json
from pathlib import Path
import re
from threading import Lock

from . import inventory

BASE = Path(__file__).parent / "refs"
BOARD = "MS-Terminator B760M D4"
_lock = Lock()
_index = None


def reference(title):
    """Retrieve from a separate corpus, require exact source identity after ranking."""
    global _index
    try:
        with _lock:
            if _index is None:
                from local_kb import Knowledge, KB
                _index = Knowledge(BASE)
                _index.encoder = KB.encoder
            _index.refresh()
            docs = _index.search(title, explicit=True)
            for item in docs:
                if item["source"] == f"知识库/{title}.md":
                    return item["text"].strip().lstrip("# ")
    except (OSError, ImportError, RuntimeError, ValueError):
        pass
    return ""


def _spoken_amount(raw):
    # 一千五 → 1500， 一千零五 → 1005。Reject ambiguous unit sequences.
    digits = dict(zip("零一二三四五六七八九两", (*range(10),2)))
    units = {"十":10,"百":100,"千":1000,"万":10000}
    if not any(c in units for c in raw):
        return None
    total, last, digit, zero = 0, 100000, None, False
    for i,c in enumerate(raw):
        if c in units:
            unit = units[c]
            if unit >= last or (digit is None and not (i==0 and c=="十")):
                return None
            total += (digit or 1) * unit
            last, digit, zero = unit, None, False
        elif c == "零":
            if not total or digit is not None or zero:
                return None
            zero = True
        elif digit is not None:
            return None
        else:
            digit = digits[c]
    if zero and digit is None:
        return None
    return total + (digit or 0) * (1 if zero else last//10)


def budget(text):
    text = re.sub(r"(?<=\d)[,，](?=\d{3})", "", text.lower())
    found = re.search(r"(?:预算|不超过|上限|最多)\s*(?:是|为|有|只有|大约|约|[:：])?\s*[￥¥]?\s*(\d+(?:\.\d+)?)\s*([万千k]?)(?![\dg])", text)
    if not found:
        found = re.search(r"(\d+(?:\.\d+)?)\s*([万千k]?)(?:元|块|人民币|预算)", text)
    if not found:
        amount = r"([零一二两三四五六七八九十百千万]{2,12})(?![零一二两三四五六七八九十百千万])"
        spoken = (re.search(r"(?:预算|不超过|上限|最多)\s*(?:是|为|有|只有|大约|约|[:：])?\s*"+amount,text)
                  or re.search(amount+r"\s*(?:元|块|人民币|预算)",text))
        return _spoken_amount(spoken[1]) if spoken else None
    if len(found[1]) > 9:
        return None
    number = float(found[1])*{"万":10000,"千":1000,"k":1000,"":1}[found[2]]
    return int(number) if 1 <= number <= 1000000 else None


def plan(text, profile, prices, lookup=None):
    lookup = lookup or reference
    limit = budget(text)
    game = bool(re.search("游戏|帧率|电竞|显卡|fps|3a", text, re.I))
    ai = bool(re.search("大模型|推理|微调|千问|ai|深度学习", text, re.I))
    ram = bool(re.search("内存|多开|剪辑|办公|编程|开发|虚拟机", text))
    disk = bool(re.search("硬盘|存储|容量|磁盘|固态|空间", text))
    cpu = bool(re.search("处理器|cpu", text, re.I))
    board = next((str(r.get("Product","")).strip() for r in profile["board"]), "")
    official = lookup(BOARD) if board.casefold() == BOARD.casefold() else ""
    sizes = [inventory._positive(r.get("Capacity")) for r in profile["memory"]]
    total = sum(sizes)/2**30 if sizes and all(sizes) else None
    lines = ["知机 · 升级顾问", *[inventory.render(profile, key) for key in ("cpu","gpu","memory","board")]]
    if official:
        lines.append("规格依据 · " + official.split("主板说明书")[0].strip())
        if len(sizes) <= 4 and sizes:
            lines.append(f"系统报告 {len(sizes)} 条，按四槽估算剩 {4-len(sizes)} 槽，需实物确认。")
    else:
        lines.append("没有命中该主板的专属资料，请先核实内存代数、插槽、容量上限和存储接口。")
    if not any((game, ai, ram, disk, cpu)):
        lines.append("请补充主要用途，例如“预算 2000 元，玩游戏和本地 AI，怎么升级？”")
    if limit is None:
        lines.append("请在问题里写明预算，例如“预算 2000 元，升级内存”。")
    if not limit or not any((game, ai, ram, disk, cpu)):
        return "\n".join(lines)
    lines.append(f"预算上限 {limit} 元。以下按本地示例价筛选，非实时报价。")
    options = []
    if ram or ai or (game and total and total < 16):
        target = 64 if re.search(r"64\s*(?:g|吉)",text,re.I) else 32
        if total is None:
            lines.append("已装内存信息不全，暂不确定扩容方案。")
        elif total < target:
            if official and re.search("DDR5", text, re.I):
                lines.append("该主板使用 DDR4，排除 DDR5。")
            kind = "DDR4 " if official else "需核对代数的 "
            options.append((f"{kind}内存 2×{target//2} GiB 套装（替换原有内存）", prices[f"ram{target}"]))
            lines.append("内存优先条件：多任务或模型运行时反复出现内存压力。先核实单槽上限与兼容列表。")
        else:
            lines.append(f"已达到 {target} GiB 参考目标，先看负载再决定是否扩容。")
    if game or ai:
        options.append(("显卡升级预留金（先验证性能瓶颈）", prices["gpu"]))
        if ai:
            lines.append("本地 AI 优先确认目标模型、量化精度和显存需求。系统内存不能直接替代独立显存。")
        lines.append(lookup("显卡升级") or "显卡下单前请核对电源、接口、机箱和软件支持。")
    if disk:
        options.append(("增配 1 TB SSD（先检查接口是否空闲）", prices["ssd1"]))
    if cpu:
        lines.append("CPU 暂缓下单。先排查单核限制，核对主板 CPU 支持列表、BIOS 和散热。")
    for label, price in options:
        gap = limit - price
        lines.append(f"• {label}，{price} 元，" + (f"单选余 {gap} 元" if gap >= 0 else f"超出 {abs(gap)} 元，排除"))
    if len(options) > 1:
        cost = sum(p for _, p in options)
        lines.append(f"合计 {cost} 元，" + (f"超出 {cost-limit} 元，请按瓶颈单选或分步升级。" if cost>limit else f"预算内余 {limit-cost} 元。"))
    if options and all(price > limit for _,price in options):
        lines.append("现有预算下建议保留原配置，暂不购买。")
    lines.append("运行目标应用时发送“性能体检”，再按实测决定。")
    return "\n".join(lines)


def _direct_reference(title):
    # Only fixed, curated files. Avoid loading the embedding model for an MCP query.
    if title not in (BOARD, "显卡升级"):
        return ""
    try:
        return (BASE/"知识库"/(title+".md")).read_text(encoding="utf-8-sig").strip().lstrip("# ")
    except OSError:
        return ""


def upgrade(text, *, direct_refs=False):
    prices = json.loads((BASE/"budget.json").read_text(encoding="utf-8-sig"))
    if not all(type(prices[k]) is int and prices[k]>0 for k in ("ram32","ram64","ssd1","gpu")):
        return "预算表不完整，请检查 refs/budget.json 的正整数估算值。"
    if not inventory._busy.acquire(False):
        return "知机正在采集硬件，请稍后重试。"
    try:
        profile = inventory.get_pc_profile()
    finally:
        inventory._busy.release()
    return plan(text, profile, prices, _direct_reference if direct_refs else None)
