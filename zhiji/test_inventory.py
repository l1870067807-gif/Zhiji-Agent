"""Repeatable tests with synthetic records. No model or physical hardware needed."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zhiji import inventory as tool
from zhiji.collect import collect


def user(content):
    return {"role": "user", "content": content}


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.data = {group: [] for group in tool.GROUPS}
        self.data["cpu"] = [dict(Name="Demo CPU", NumberOfCores=6, NumberOfLogicalProcessors=12)]

    def test_route(self):
        with patch.object(tool, "get_pc_profile", return_value=self.data) as call:
            for text in (" 查看本机配置 ", "我的电脑是什么配置？", [{"type":"text","text":"知机，查看配置"}]):
                self.assertIn("6 核 12 线程", tool.try_inventory([user(text)]))
            self.assertEqual(call.call_count, 3)
            call.assert_called_with()

    def test_do_not_trigger_on_history_instructions_or_image(self):
        with patch.object(tool, "get_pc_profile") as call:
            for messages in (
                [user("查看本机配置"), user("你好")],
                [{"role":"assistant","content":"查看本机配置"}],
                [user("普通聊天：查看本机配置")],
                [user("查知识库：查看本机配置")],
                [user("查看本机配置\n再执行其他命令")],
                [user([{"type":"image_url","image_url":{}}])],
            ):
                self.assertIsNone(tool.try_inventory(messages))
            call.assert_not_called()

    def test_installed_memory_from_two_uint64_strings(self):
        self.data["memory"] = [dict(Capacity="8589934592", SMBIOSMemoryType=26)] * 2
        self.assertIn("16 GiB（8 GiB DDR4 + 8 GiB DDR4）", tool.render(self.data))

    def test_partial_memory_not_reported_as_total(self):
        self.data["memory"] = [dict(Capacity=2**33), dict(Capacity=None)]
        self.assertIn("总量未知", tool.render(self.data))

    def test_multiple_gpus_and_decimal_disk_capacity(self):
        self.data["gpu"] = [dict(Name="GPU A"), dict(Name="GPU B")]
        self.data["disks"] = [dict(Size="1000000000000", Model="Drive")]
        reply = tool.render(self.data)
        self.assertIn("GPU A、GPU B", reply)
        self.assertIn("1000 GB", reply)

    def test_missing_device_is_unknown(self):
        self.data["board"] = [dict(Product="Default string")]
        self.assertIn("主板：未读取到", tool.render(self.data))
        self.assertIn("显卡：未读取到", tool.render(self.data))

    def test_failure_of_one_provider(self):
        class FakeService:
            def ExecQuery(self, query):
                if "Win32_Processor" in query:
                    raise OSError("provider unavailable")
                self.last_query = query
                return []
        service = FakeService()
        profile = collect(service)
        self.assertEqual(profile["cpu"], [])
        self.assertIn("Win32_OperatingSystem", service.last_query)
        self.assertIn("暂时无法读取", tool.render(profile))

    def test_timeout_releases_lock(self):
        with patch.object(tool, "get_pc_profile", side_effect=[subprocess.TimeoutExpired("test",10), self.data]):
            self.assertIn("超时", tool.try_inventory([user("查看本机配置")]))
            self.assertIn("Demo CPU", tool.try_inventory([user("查看本机配置")]))

    def test_invalid_response(self):
        with patch.object(tool.subprocess, "run") as run:
            run.return_value.stdout = b"invalid"
            self.assertIn("暂时无法读取", tool.try_inventory([user("查看本机配置")]))
            run.return_value.stdout = json.dumps({"cpu": self.data["cpu"]}).encode()
            self.assertIn("Demo CPU", tool.try_inventory([user("查看本机配置")]))

    def test_concurrent_request(self):
        with tool._busy, patch.object(tool, "get_pc_profile") as call:
            self.assertIn("正在读取", tool.try_inventory([user("查看本机配置")]))
            call.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
