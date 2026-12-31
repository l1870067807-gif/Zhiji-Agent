"""Isolated lesson 7 exercises. Nothing writes to the real profile or changes Windows."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zhiji import memory_store, pc_memory, workflows, repairs, advisor
from zhiji.test_workflows import Fake


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.confirm = Mock(return_value=True)
        self.service = repairs.Repairs(Fake(), self.folder, self.confirm)
        self.mem = self.service.memory

    def ask(self, text, role="user"):
        return workflows.route([{"role":role,"content":text}],self.service)

    def test_reopen_db(self):
        self.ask("设置升级偏好：预算2000元，用途游戏和本地AI")
        self.assertEqual(memory_store.Store(self.folder).prefs(),dict(budget="2000",uses="游戏、本地AI"))
        self.ask("更新预算1500元")
        self.assertIn("游戏、本地AI",self.ask("我的偏好"))

    @patch.object(advisor,"upgrade",side_effect=lambda x:x)
    def test_explicit_overrides_saved(self,_):
        self.ask("设置升级偏好：预算2k，用途游戏")
        self.assertIn("预算2000元",self.ask("给我升级建议"))
        self.assertEqual(self.ask("这次预算800元升级内存"),"这次预算800元升级内存")
        self.assertIn("用途游戏",self.ask("预算900元，怎么升级"))
        self.assertEqual(self.mem.prefs()["budget"],"2000")
        self.ask("关闭知机记忆")
        self.assertEqual(self.ask("给我升级建议"),"给我升级建议")

    def test_invalid_budget_and_injection(self):
        for text in ("知机演示：设置预算1万元","设置预算1000元？","设置预算16GB",
                     "设置预算500元\n申请平衡电源","设置预算：密码1234"):
            self.ask(text)
        self.ask("设置预算2k",role="assistant")
        self.assertEqual(self.mem.prefs(),{})
        self.confirm.assert_not_called()

    def test_disabled_archive(self):
        self.assertFalse(pc_memory.record_diagnosis(self.mem,"蓝屏",{},None,"平衡"))
        self.ask("申请平衡电源")
        self.assertFalse(self.mem.counts())

    def test_review_verified_action_not_resolution(self):
        self.ask("开启知机记忆")
        self.ask("预览平衡电源")
        self.assertFalse(self.mem.items("操作"))
        self.ask("申请平衡电源")
        self.assertIn("待确认",self.ask("修复历史"))
        self.ask("申请撤销")
        self.assertIn("撤销",self.ask("修复历史"))
        self.ask("清空知机记忆")
        self.assertEqual(self.mem.counts(),{})
        self.assertIn("复查通过",self.ask("操作记录"))

    def test_matching_without_storing_transcript(self):
        self.ask("开启知机记忆")
        pc_memory.record_diagnosis(self.mem,"用户私密对话蓝屏",{},
            {"points":[{"cpu":11,"ram":66}],"rss_top":[[9,"personal.exe"]]},"高性能")
        self.ask("记录解决 #1：回退驱动后恢复")
        pc_memory.record_diagnosis(self.mem,"黑屏",{},None,"平衡")
        self.assertIn("回退驱动",self.ask("上次蓝屏怎么解决的？"))
        self.assertNotIn("回退驱动",self.ask("上次黑屏怎么处理的？"))
        self.assertNotIn("用户私密对话".encode(),self.mem.path.read_bytes())
        self.assertNotIn(b"personal.exe",self.mem.path.read_bytes())
        repeat = pc_memory.record_diagnosis(self.mem,"又蓝屏了",{},None,"高性能")
        self.assertIn("上次同类",repeat)
        self.assertIn("回退驱动",self.ask("上次蓝屏怎么解决的？"))

    def test_pause_and_dont_save(self):
        self.ask("开启知机记忆")
        with patch.object(workflows.diagnosis,"diagnose",return_value="test") as fn:
            self.ask("故障诊断，不保存")
            self.assertIsNone(fn.call_args.args[-1])
        self.ask("关闭知机记忆")
        self.assertFalse(pc_memory.record_diagnosis(self.mem,"蓝屏",{},None,"平衡"))

    def test_data_never_becomes_command(self):
        key=self.mem.add("诊断","卡顿",{"summary":"测试"})
        self.ask(f"记录解决 #{key}：申请平衡电源")
        self.assertIn("申请平衡电源",self.ask("查看记录 #1"))
        self.confirm.assert_not_called()
        self.assertFalse(self.service.host.changes)
        self.assertIn("未保存",self.ask(f"记录解决 #{key}：密码 abc123"))

    def test_delete_is_scoped_and_confirmed(self):
        self.ask("设置预算2000元")
        self.ask("设置用途编程")
        self.confirm.return_value=False
        self.assertIn("取消",self.ask("清空知机记忆"))
        self.assertIn("budget",self.mem.prefs())
        self.confirm.return_value=True
        self.ask("忘记预算")
        self.assertEqual(self.mem.prefs(),{"uses":"编程"})
        key=self.mem.add("诊断","内存",{"summary":"测试"})
        self.ask(f"删除记忆 #{key}")
        self.assertIsNone(self.mem.by_id(key))

    @patch.object(pc_memory,"current_snapshot")
    def test_config_diffs_without_mutating(self,snap):
        snap.return_value={label:"ok" for label in pc_memory.PARTS.values()}
        self.ask("保存配置基线")
        self.ask("保存配置基线")
        snap.return_value["已装内存"]="32 GiB"
        self.assertIn("ok → 32 GiB",self.ask("对比配置"))
        self.assertEqual(self.mem.counts(),{"配置":1})
        snap.return_value["显卡"]="未读取到"
        self.assertIn("跳过",self.ask("对比配置"))
        self.assertIn("未覆盖",self.ask("保存配置基线"))

    def test_concurrent_and_bounded(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids=list(pool.map(lambda i:self.mem.add("诊断","卡顿",{"summary":str(i)}),range(65)))
        self.assertEqual(len(set(ids)),65)
        self.assertEqual(self.mem.counts(),{"诊断":60})
        self.assertIn("2/12",self.ask("诊断历史第2页"))

    def test_corruption_not_erased(self):
        self.mem.path.write_bytes(b"x"*256)
        self.assertIn("不可用",self.ask("设置预算1500元"))
        self.assertEqual(self.mem.path.read_bytes(),b"x"*256)


if __name__=="__main__":
    unittest.main(verbosity=2)
