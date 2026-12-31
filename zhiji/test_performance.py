"""Deterministic replay. Does not stress hardware or read running applications."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zhiji import perf_sample as worker
from zhiji import performance as perf
from zhiji import function_calling as fc


def example():
    return [dict(cpu=20, core=35, ram=48, gpu=12, disk=3, free_gib=6) for _ in range(3)]


class TestPerformance(unittest.TestCase):
    def test_one_logical_processor(self):
        old = {(7, 123): (10, 2, 0, "a")}
        new = {(7, 123): (13, 5, 7*worker.MIB, "a")}
        cpu, mem = worker.rank(old, new, 12)
        self.assertAlmostEqual(cpu[0][0], 100/12)
        self.assertEqual(mem, [(7, "a (7)")])

    def test_pid_reuse_exited_and_started(self):
        old = {(7, 123): (10, 2, 0, "a"), (5, 1): (10, 2, 0, "c")}
        new = {(7, 124): (13, 5, 10, "b")}
        cpu, mem = worker.rank(old, new, 12)
        self.assertEqual(cpu, [])
        self.assertEqual(mem[0][1], "b (7)")

    def test_top_three_only(self):
        old = {(i, i): (1, 0, 0, "p") for i in range(1, 6)}
        new = {(i, i): (3, i, i*worker.MIB, "p") for i in range(1, 6)}
        cpu, rss = worker.rank(old, new, 12)
        self.assertEqual(len(cpu), 3)
        self.assertEqual([r[0] for r in rss], [5, 4, 3])

    def test_mib_per_second(self):
        self.assertEqual(worker.rates((0, 0, 0), (2, 4*worker.MIB, 2*worker.MIB)), [2, 1])
        for start, end in [(None, None), ((1, 2, 2), (1, 4, 4)), ((1, 3, 3), (2, 2, 4))]:
            self.assertEqual(worker.rates(start, end), (None, None))

    def test_disk_filter_and_idle_inversion(self):
        api = Mock()
        rows = [("_Total", 0, 0), ("0 C: E:", 0, 87), ("1 F:", 1, 26), ("2", 2, 0)]
        api.counter_array.side_effect = [(0, 500, 4, []), (0, 500, 4, rows)]
        self.assertEqual(worker.disk_activity((api, 1, 2)), 74)
        self.assertIsNone(worker.disk_activity(None))

    def test_spike_vs_repeated(self):
        pts = example()
        pts[0]["cpu"] = 99
        self.assertIn("仅一次偏高", perf.analyze(pts))
        pts[1]["cpu"] = 85
        self.assertIn("整机 CPU 有 2/3 次", perf.analyze(pts))
        self.assertNotIn("未见反复", perf.analyze(pts))

    def test_multiple_signals(self):
        pts = example()
        for p in pts:
            p.update(core=99, ram=90, disk=92, gpu=96)
        text = perf.analyze(pts)
        self.assertEqual(text.count("3/3"), 4)
        self.assertNotIn("整机 CPU", text)

    def test_missing_is_not_zero(self):
        pts = example()
        for p in pts:
            p.update(gpu=None, disk=None)
        report = perf.render(dict(end="12:00", seconds=3, points=pts, read=None, write=None,
                                  cpu_top=[], rss_top=[], skipped=2))
        self.assertIn("最忙 GPU 引擎：未读到", report)
        self.assertIn("部分读数缺失", report)
        self.assertIn("2 次进程读取失败", report)

    def test_timeout_and_lock(self):
        with patch.object(perf.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 12)) as run:
            with perf.BUSY:
                self.assertIn("正在采样", perf.get_performance())
            run.assert_not_called()
            self.assertIn("超时", perf.get_performance())
            self.assertFalse(perf.BUSY.locked())

    def test_shortcut_never_loads_model(self):
        infer = Mock()
        with patch.object(perf, "get_performance", return_value="report"):
            self.assertEqual(fc.try_tools([dict(role="user", content="性能体检")], infer), "report")
        infer.assert_not_called()

    def test_change_requests_do_not_sample(self):
        infer = Mock()
        for text in ("知机演示：帮我关闭占用最高的进程", "帮我清理内存", "知机，终止 CPU 占用高的程序"):
            self.assertIn("只读", fc.try_tools([dict(role="user", content=text)], infer))
        infer.assert_not_called()

    def test_demo_no_second_inference(self):
        call = dict(id="id1", type="function", function=dict(name="get_performance", arguments="{}"))
        infer = Mock(return_value=dict(finish_reason="tool_calls", message=dict(role="assistant", tool_calls=[call])))
        with patch.dict(fc.HANDLERS, get_performance=Mock(return_value="local only")):
            result = fc.try_tools([dict(role="user", content="知机演示：我的电脑为什么卡")], infer)
            self.assertIn("local only", result)
            infer.assert_called_once()
            call["function"]["arguments"] = '{"seconds":100}'
            with self.assertRaises(ValueError):
                fc.parse_call(infer.return_value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
