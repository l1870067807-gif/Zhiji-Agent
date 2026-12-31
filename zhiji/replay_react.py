"""Use the real local planner against two simulated PCs. No live diagnostic tools."""
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pet_bridge
from zhiji import react

QUESTION = "电脑现在很卡"


def replay(infer, disk):
    point = dict(cpu=10, core=44, disk=disk, gpu=1, ram=60, free_gib=4)
    sample = dict(points=[point] * 3, seconds=3)
    health = {"disks":[0], "volumes":[["C", 60, 40]],
              "events":{"counts":{}, "capped":False}}
    with patch.object(react.performance, "read_samples", return_value=sample), \
         patch.object(react.diagnosis, "probe", return_value=health), \
         patch.object(react.repairs, "power_name", return_value="平衡"):
        return react.run(QUESTION, infer)


if __name__ == "__main__":
    pet_bridge.WORKER = 18191
    print("教学回放 · 本地千问真实选择，检查结果全部模拟，不代表本机状态。", flush=True)
    print("同一句提问「" + QUESTION + "」，只改变磁盘忙碌率，对比第二项。", flush=True)
    try:
        for label, disk in (("A", 2), ("B", 99)):
            print(f"\n{label} 组 · 三次磁盘忙碌率均为 {disk}%", flush=True)
            print(replay(pet_bridge.infer_local_tools, disk), flush=True)
    finally:
        pet_bridge.engine.stop()
