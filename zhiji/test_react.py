"""Offline boundary and orchestration tests. No real inference or machine probes."""
from pathlib import Path
import sys
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zhiji import react as r, health_probe, replay_react


def user(content):
    return {"role":"user", "content":content}


def call(name, args="{}"):
    item = {"type":"function", "id":"id-"+name, "function":{"name":name, "arguments":args}}
    return {"finish_reason":"tool_calls", "message":{"role":"assistant", "tool_calls":[item]}}


DONE = {"finish_reason":"stop", "message":{"role":"assistant", "content":"DONE"}}


class PlannerTests(TestCase):
    def setUp(self):
        self.samplers = {}
        for owner, key, value in [
            (r.repairs, "power_name", "平衡"),
            (r.performance, "read_samples", "busy"),
            (r.diagnosis, "probe", {}),
        ]:
            mock = patch.object(owner, key, return_value=value)
            self.samplers[key] = mock.start()
            self.addCleanup(mock.stop)

    def test_feedback_is_linked_and_scoped(self):
        infer = Mock(side_effect=[call("read_power"), call("read_events"), DONE])
        msg = [user("不要带上旧的私密数据"), user([{"type":"text","text":"知机演示：智能排查：耗电"}])]
        out = r.handle(msg, infer)
        self.assertIn("2. 系统事件", out)
        self.assertIn("千问未选择更多", out)
        req = infer.call_args_list[1].args[0]
        self.assertNotIn("私密", str(req))
        self.assertNotIn("read_power", str(req["tools"]))
        history = req["messages"]
        self.assertEqual(len(history), 4)
        self.assertEqual(history[-1]["role"], "tool")
        self.assertEqual(history[-1]["tool_call_id"], history[-2]["tool_calls"][0]["id"])
        self.assertIn("平衡", history[-1]["content"])
        self.samplers["probe"].assert_called_once_with("events")

    def test_observation_changes_second_action(self):
        def infer(req):
            if len(req["messages"]) == 2:
                return call("sample_load")
            if len(req["messages"]) == 4:
                return call("check_storage" if "最忙物理盘" in req["messages"][-1]["content"] else "read_power")
            return DONE
        self.assertIn("2. 电源计划", replay_react.replay(infer, 2))
        self.assertIn("2. 存储检查", replay_react.replay(infer, 99))

    def test_reject_actions(self):
        many = call("read_power")
        many["message"]["tool_calls"] *= 2
        for invalid in (many, call("apply_power"), call("get_pc_profile"), call("read_power",'{"x":1}'),
                        call("read_power","[]"), dict(call("read_power"), finish_reason="length"), {}):
            with self.subTest(invalid=invalid):
                self.assertIn("拦截", r.run("耗电", Mock(return_value=invalid)))
        for mock in self.samplers.values():
            mock.assert_not_called()

    def test_plain_text_never_dispatches(self):
        text = {"finish_reason":"stop","message":{"role":"assistant","content":"read_power 已修复"}}
        result = r.run("耗电", Mock(return_value=text))
        self.assertNotIn("已修复", result)
        self.samplers["power_name"].assert_not_called()

    def test_repeat(self):
        result = r.run("耗电", Mock(return_value=call("read_power")))
        self.samplers["power_name"].assert_called_once()
        self.assertIn("拦截", result)
        self.assertIn("平衡", result)

    def test_three_step_limit(self):
        infer = Mock(side_effect=[call(n) for n in r.TOOLS])
        self.assertIn("达到 3 项", r.run("卡顿", infer))
        self.assertEqual(infer.call_count, 3)
        self.samplers["power_name"].assert_not_called()

    def test_no_late_probe(self):
        with patch.object(r, "monotonic", side_effect=[0,1,46]):
            result = r.run("耗电", Mock(return_value=call("read_power")))
        self.assertIn("时间预算", result)
        self.samplers["power_name"].assert_not_called()

    def test_partial_results_and_unlock(self):
        infer = Mock(side_effect=[call("read_power"), TimeoutError(), DONE])
        result = r.handle([user("智能排查：耗电")], infer)
        self.assertIn("平衡", result)
        self.assertIn("繁忙", result)
        self.assertIn("未选择检查", r.handle([user("多步排查：卡")], infer))

    def test_no_fallthrough_on_denial(self):
        infer = Mock()
        for q in ("不要读日志", "别检查本机", "只查电源", "清理内存", "申请平衡电源", "帮我修复系统"):
            self.assertIn("未读取", r.handle([user("智能排查："+q)], infer))
        for q in ("智能排查", "智能排查帮助", "智能排查：\n卡", "智能排查" + "卡"*181):
            self.assertEqual(r.HELP, r.handle([user(q)], infer))
        infer.assert_not_called()

    def test_other_routes(self):
        for q in ("故障诊断", "普通聊天：智能排查", "知识库：智能排查", "申请平衡电源",
                  [{"type":"image_url"}, {"type":"text","text":"智能排查：蓝屏"}]):
            self.assertIsNone(r.handle([user("智能排查：耗电"), user(q)], None))
        self.assertIn("需要本地千问", r.handle([user("智能排查：卡")], None))

    def test_busy(self):
        with r.BUSY:
            self.assertIn("正在进行", r.handle([user("智能排查：卡")], Mock()))

    def test_unknown_never_becomes_healthy(self):
        self.samplers["probe"].side_effect = [OSError(), {}]
        out = r.run("卡", Mock(side_effect=[call("read_events"), call("check_storage"), call("sample_load")]))
        self.assertIn("未知", out)
        self.assertIn("未读到", out)
        self.assertNotIn("正常", out)

    def test_priority_and_event_cap(self):
        self.samplers["probe"].return_value = dict(events=dict(counts={"磁盘坏块事件 7":[2,""]}, capped=True))
        out = r.run("掉盘", Mock(side_effect=[call("read_events"), DONE]))
        self.assertIn("优先备份", out)
        self.assertIn("120 条", out)
        self.assertIn("×2", out)

    def test_low_volume_and_alarm(self):
        self.samplers["probe"].return_value = dict(disks=[1], volumes=[["C",5,95]])
        out = r.run("掉盘", Mock(side_effect=[call("check_storage"), DONE]))
        self.assertIn("优先备份", out)
        self.assertIn("C 盘空间偏紧", out)

    def test_minimal_feedback(self):
        row = dict(cpu=1,core=2,gpu=None,disk=1,ram=10,free_gib=4)
        self.samplers["read_samples"].return_value = dict(points=[row]*3, seconds=3,
                                                          rss_top=[[42,"private.exe"]])
        infer = Mock(side_effect=[call("sample_load"), DONE])
        result = r.run("卡顿", infer)
        self.assertNotIn("private.exe", str(infer.call_args_list)+result)
        self.assertIn("读数不全", result)

    def test_scoped_collection(self):
        with patch.object(health_probe,"events",autospec=True) as log, \
             patch.object(health_probe,"disks",autospec=True) as disk, \
             patch.object(health_probe,"volumes",autospec=True) as vol:
            self.assertEqual(set(health_probe.collect("events")), {"events"})
            disk.assert_not_called()
            vol.assert_not_called()
            self.assertEqual(set(health_probe.collect("storage")), {"disks","volumes"})
            log.assert_called_once()
            self.assertEqual(set(health_probe.collect("all")), {"events","disks","volumes"})


if __name__ == "__main__":
    main()
