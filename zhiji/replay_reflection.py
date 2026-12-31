"""A standalone experiment, never connected to the desktop repair manager."""
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zhiji import reflection


def experiment():
    import pet_bridge
    # This command owns its own Engine and a separate loopback port in this process.
    original_port = pet_bridge.WORKER
    pet_bridge.WORKER = 18192
    worker = pet_bridge.Engine()
    print("独立实验 · 加载本地文字模型，仅关闭本实验创建的推理进程。", flush=True)
    try:
        worker.ensure("text")
        child = worker.proc
        time.sleep(1)
        before = reflection.sample()
        if child.poll() is not None:
            raise RuntimeError("测试模型提前退出，无法比较。")
        worker.stop()
        if child.poll() is None:
            raise RuntimeError("无法核实测试模型已退出。")
        after = reflection.sample()
        print("已核实独立测试进程退出。两组均为本机实测，其他程序也会影响读数。")
        print(reflection.report(reflection.compare("model", False, before, after)))
    finally:
        try:
            worker.stop()
        finally:
            pet_bridge.WORKER = original_port


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="临时加载独立千问模型，测量释放前后读数")
    if parser.parse_args().live:
        experiment()
    else:
        print(reflection.demo())
