"""A classroom replay of the real rules, using synthetic numbers, not a stress test."""
from copy import deepcopy
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zhiji.performance import analyze
from zhiji.perf_sample import rank


def experiment():
    # No OS calls. Change these samples, then predict the result before rerunning.
    baseline = [dict(cpu=18, core=45, ram=58, gpu=17, disk=2) for _ in range(3)]
    for label, key, values in (
        ("短促尖峰", "cpu", [18, 98, 25]),
        ("反复偏高", "cpu", [92, 65, 88]),
        ("整机均值不高，但每次都有逻辑核很忙", "core", [99, 97, 96]),
        ("显卡计数器不可用", "gpu", [None, None, None]),
        ("低于和正好达到内存提示线", "ram", [84, 85, 86]),
    ):
        samples = deepcopy(baseline)
        for point, value in zip(samples, values):
            point[key] = value
        print(f"\n{label} · {key} = {values}")
        print(analyze(samples))

    print("\n同一个进程，经过 3 秒，累计 CPU 时间从 2 秒增至 5 秒")
    start = {(7, 123): (10, 2, 0, "example")}
    end = {(7, 123): (13, 5, 0, "example")}
    for logical in (4, 8, 12):
        cpu, _ = rank(start, end, logical)
        print(f"{logical:2} 个逻辑处理器 → 占整机 {cpu[0][0]:.2f}%")


if __name__ == "__main__":
    experiment()
