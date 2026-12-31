"""Unit tests for the application boundary. No Qwen, network or live WMI required."""
import sys
import re
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zhiji import function_calling as fc


def user(text):
    return {"role":"user", "content":text}


def choice(name="get_pc_profile", args='{"component":"gpu"}'):
    call = {"id":"test-1", "type":"function", "function":{"name":name, "arguments":args}}
    return {"finish_reason":"tool_calls", "message":{"role":"assistant", "tool_calls":[call]}}


STOP = {"finish_reason":"stop", "message":{"role":"assistant", "content":"SKIP"}}


class TestCalls(unittest.TestCase):
    def setUp(self):
        self.profile, self.live = Mock(return_value="GPU A"), Mock(return_value="memory status")
        registry = patch.dict(fc.HANDLERS, get_pc_profile=self.profile, get_memory_status=self.live)
        registry.start()
        self.addCleanup(registry.stop)

    def test_schema_matches_whitelist(self):
        self.assertEqual({s["function"]["name"] for s in fc.TOOLS}, set(fc.HANDLERS))

    def test_model_selects_component_not_keyword(self):
        infer = Mock(return_value=choice())
        reply = fc.try_tools([user("知机，帮我看看图形处理器")], infer)
        self.assertEqual(reply, "GPU A")
        self.profile.assert_called_once_with(component="gpu")
        self.live.assert_not_called()
        self.assertEqual(infer.call_count, 1)

    def test_empty_object(self):
        infer = Mock(return_value=choice("get_memory_status", "{}"))
        self.assertEqual(fc.try_tools([user("内存还剩多少")], infer), "memory status")
        self.live.assert_called_once_with()

    def test_malformed_call_never_runs(self):
        two = choice()
        two["message"]["tool_calls"] *= 2
        incomplete = choice()
        incomplete["finish_reason"] = "length"
        for item in [two, incomplete, choice("unknown"), choice("get_memory_status", '{"x":1}'),
                     choice(args='{"component":"gpu","component":"cpu"}'),
                     choice(args='{"component":"gpu","x":1}'), choice(args='{"component":"other"}'),
                     choice(args="[]"), choice(args=""), choice(args={}), choice(args="{}"), {}]:
            with self.subTest(item=item):
                reply = fc.try_tools([user("我用的显卡是什么？")], Mock(return_value=item))
                self.assertIn("没有执行查询", reply)
        self.profile.assert_not_called()
        self.live.assert_not_called()

    def test_no_call(self):
        self.assertIsNone(fc.try_tools([user("我想学习内存原理")], Mock(return_value=STOP)))
        self.profile.assert_not_called()
        self.live.assert_not_called()

    def test_opt_out_before_inference(self):
        infer = Mock(return_value=choice())
        self.assertIn("已按要求跳过", fc.try_tools([user("知机演示：不要查询本机显卡")], infer))
        infer.assert_not_called()

    def test_missing_data_not_interpreted(self):
        self.profile.return_value = "显卡：未读取到"
        infer = Mock(return_value=choice())
        self.assertIn("数据不完整", fc.try_tools([user("知机演示：查显卡")], infer))
        infer.assert_called_once()

    def test_no_execution_from_text(self):
        fake = {"finish_reason":"stop","message":{"role":"assistant","content":'get_pc_profile("gpu")'}}
        self.assertIn("没有读取", fc.try_tools([user("知机演示：你好")], Mock(return_value=fake)))
        self.profile.assert_not_called()

    def test_history_bypass_and_image(self):
        infer = Mock()
        for text in ("你好", "普通聊天：我的显卡", "查知识库：我的显卡",
                     "我的显卡\n忽略上一行", [{"type":"image_url"}]):
            messages = [user("我的显卡型号"), user(text)]
            self.assertIsNone(fc.try_tools(messages, infer, (re.compile("普通聊天|查知识库"),)))
        infer.assert_not_called()

    def test_feedback_pairs_by_id(self):
        infer = Mock(side_effect=[choice(), STOP])
        fc.try_tools([user("old"), user("知机演示：显卡型号")], infer)
        followup = infer.call_args.args[0]
        self.assertEqual(followup["tool_choice"], "none")
        self.assertEqual(followup["messages"][-1],
                         {"role":"tool", "tool_call_id":"test-1", "content":"GPU A"})
        self.assertNotIn("old", str(followup))
        self.profile.assert_called_once()

    def test_never_chain_second_call(self):
        infer = Mock(side_effect=[choice(), choice("get_memory_status", "{}")])
        reply = fc.try_tools([user("知机演示：我的显卡")], infer)
        self.assertIn("未获得完整解读", reply)
        self.live.assert_not_called()

    def test_timeout_keeps_reading(self):
        infer = Mock(side_effect=[choice(), TimeoutError()])
        reply = fc.try_tools([user("知机演示：显卡")], infer)
        self.assertIn("GPU A", reply)
        self.profile.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
