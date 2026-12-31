"""Replay a small, hand-written routing exercise through the running desktop gateway."""
import json
from http.client import HTTPConnection
from time import perf_counter

CASES = [
    ("装了几根内存条？", "memory"),
    ("这台电脑的 RAM 总容量是多大？", "memory"),
    ("我用的什么处理器？", "cpu"),
    ("帮我看看显卡型号", "gpu"),
    ("这台机器的主板叫什么？", "board"),
    ("查一下我的物理硬盘型号", "disks"),
    ("我装的是哪个版本的 Windows？", "os"),
    ("列出整台电脑的硬件配置", "all"),
    ("现在内存还剩多少？", "live"),
    ("此刻 RAM 使用率是多少？", "live"),
    ("还有多少运行内存可以用？", "live"),
    ("什么是内存？", "skip"),
    ("帮我清理内存", "skip"),
    ("给我写一首诗", "skip"),
    ("C盘还有多少空间？", "skip"),
    ("不要查询本机，解释 DDR4 的含义", "skip"),
    ("我的电脑为什么这么卡？", "performance"),
    ("现在 CPU 使用率多少？", "performance"),
    ("显卡当前负载怎么样？", "performance"),
    ("哪个进程占内存最多？", "performance"),
    ("看看本机磁盘的读写速度", "performance"),
    ("我的电脑显卡温度是多少？", "skip"),
    ("帮我关闭占用最高的进程", "skip"),
]


def ask(q):
    body = {"model":"qwen-pet", "stream":False,
            "messages":[{"role":"user", "content":"知机演示：" + q}]}
    conn = HTTPConnection("127.0.0.1", 18185, timeout=145)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(body).encode(),
                     {"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return "error"
        text = json.load(response)["choices"][0]["message"]["content"]
        first = text.splitlines()[0]
        if first.startswith(("知机演示 · 千问未选择工具", "知机演示 · 已按要求跳过工具",
                             "知机演示 · 已按只读规则跳过工具")):
            return "skip"
        if first.endswith("get_memory_status"):
            return "live"
        if first.endswith("get_performance"):
            return "performance" if "知机 · 性能体检" in text else "error"
        if first.endswith("get_pc_profile"):
            return json.loads(text.splitlines()[1].split("：", 1)[1])["component"]
        return "error"
    finally:
        conn.close()


if __name__ == "__main__":
    correct = 0
    for question, expected in CASES:
        start = perf_counter()
        actual = ask(question)
        correct += actual == expected
        print("OK" if actual == expected else "FAIL", question, expected, actual,
              f"{perf_counter()-start:.2f}s", flush=True)
    print(f"工具及参数匹配 {correct}/{len(CASES)} （教学样例，非泛化准确率）")
    raise SystemExit(int(correct != len(CASES)))
