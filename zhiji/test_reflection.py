"""Offline evidence and approval tests. No live process, power plan or profile edits."""
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zhiji import reflection as rf, repairs, workflows
from zhiji.test_workflows import Fake, HIGH


BASE = rf.Window((4.0, 3.98, 4.02), (10, 11, 12))
MORE = rf.Window((5.98, 6, 6.02), (12, 13, 14))


class EvidenceTests(TestCase):
    def test_sample_aggregates_only(self):
        with patch.object(rf.psutil,"cpu_percent",side_effect=[20,10,30]) as cpu, \
             patch.object(rf.psutil,"virtual_memory",return_value=Mock(available=4*2**30)):
            self.assertEqual(rf.sample(),rf.Window((4,4,4),(20,10,30)))
            self.assertEqual(cpu.call_count,3)
            cpu.assert_called_with(interval=0.5)

    def test_invalid_windows(self):
        for values in [((1,2),(1,2,3)), ((1,-1,2),(2,3,4)), ((1,2,3),(1,2,101)),
                       ((1,float("nan"),3),(2,3,4)), ((1,2,3),(1,float("inf"),3))]:
            with self.assertRaises(ValueError):
                rf.Window(*values)
        self.assertIsNone(rf.capture(lambda: "busy"))

    def test_median_and_threshold(self):
        after = rf.Window((4.24,4.25,4.38), (14,15,20))
        out = rf.compare("model",False,BASE,after)
        self.assertEqual(out.code,"gain")
        self.assertIn("+0.25 GiB",out.summary)
        self.assertIn("+4.0 个百分点",out.summary)

    def test_direction(self):
        self.assertEqual(rf.compare("model",False,BASE,BASE).code,"flat")
        self.assertEqual(rf.compare("model",False,MORE,BASE).code,"loss")

    def test_noise(self):
        for after in (rf.Window(MORE.free,(25,26,27)),rf.Window((5,6,7),BASE.cpu),
                      rf.Window(MORE.free,(11,12,50))):
            self.assertEqual(rf.compare("model",False,BASE,after).code,"noisy")

    def test_different_objectives(self):
        for a,undo,code in (("model",False,"gain"),("power",False,"power"),("model",True,"undo")):
            self.assertEqual(rf.compare(a,undo,BASE,MORE).code,code)
        self.assertIn("未测功耗",rf.compare("power",False,BASE,MORE).summary)


class IntegrationTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.host = Fake()
        self.host.sample = Mock(side_effect=[BASE,MORE])
        self.confirm = Mock(return_value=True)
        self.manager = repairs.Repairs(self.host,tmp.name,self.confirm)
        self.db = self.manager.memory

    def ask(self,q):
        return workflows.route([{"role":"user","content":q}],self.manager)

    def test_demo_and_help_no_side_effects(self):
        self.assertIn("模拟",self.ask("修复验证演示"))
        self.assertIn("3 次",self.ask("修复验证"))
        self.ask("预览平衡电源")
        self.ask("知机演示：申请释放模型")
        self.assertFalse(self.db.path.exists())
        self.assertFalse(self.host.changes)
        self.host.sample.assert_not_called()
        self.confirm.assert_not_called()

    def test_cancel_and_noop(self):
        self.confirm.return_value = False
        self.ask("申请平衡电源")
        self.host.state["model"]="off"
        self.ask("申请释放模型")
        self.host.sample.assert_not_called()
        self.assertFalse(self.host.changes)

    def test_order(self):
        steps = []
        def approve(text):
            self.assertIn("可用内存",text)
            steps.append("consent")
            return True
        def sample():
            steps.append(self.host.state["model"])
            return BASE
        self.host.sample.side_effect = sample
        self.confirm.side_effect = approve
        out = self.ask("申请释放模型")
        self.assertEqual(steps,["consent","text","off"])
        self.assertEqual(self.host.changes,[("model","off")])
        self.assertIn("未见明显",out)
        self.assertFalse(self.db.items("操作"))

    def test_identity_changed_in_baseline(self):
        self.host.identity = Mock(side_effect=[1,1,2])
        self.assertIn("采样期间",self.ask("申请释放模型"))
        self.assertFalse(self.host.changes)
        self.assertFalse(self.manager.snapshot.exists())

    def test_failure_no_after_sample(self):
        self.host.change = Mock(side_effect=OSError())
        out = self.ask("申请平衡电源")
        self.assertIn("操作失败",out)
        self.assertNotIn("修复验证",out)
        self.host.sample.assert_called_once()

    def test_missing_before_does_not_fake_gain(self):
        self.host.sample.side_effect = [OSError(), MORE]
        self.assertIn("操作前采样不完整",self.ask("申请释放模型"))
        self.assertEqual(self.host.changes,[("model","off")])

    def test_missing_after_does_not_retry(self):
        self.host.sample.side_effect = [BASE, RuntimeError()]
        out = self.ask("申请释放模型")
        self.assertIn("操作后采样不完整",out)
        self.assertEqual(self.host.changes,[("model","off")])
        self.assertIn("复查通过", self.ask("操作记录"))
        self.assertIn("撤销释放模型",self.ask("预览撤销"))

    def test_changed_after_success(self):
        def external_change():
            if self.host.changes:
                self.host.state["power"] = HIGH
            return MORE
        self.host.sample.side_effect = external_change
        self.assertIn("无法确认目标仍生效",self.ask("申请平衡电源"))
        self.assertIn("无法确认目标仍生效",self.ask("操作记录"))
        self.assertEqual(len(self.host.changes),1)

    def test_undo_requires_fresh_approval(self):
        self.host.sample.side_effect = [BASE,MORE,MORE,BASE]
        self.ask("申请释放模型")
        out = self.ask("申请撤销")
        self.assertIn("已恢复原状态",out)
        self.assertNotIn("反而减少",out)
        self.assertEqual(self.confirm.call_count,2)
        self.assertEqual(self.host.sample.call_count,4)

    def test_history_feedback_and_conflict(self):
        self.ask("开启知机记忆")
        self.assertIn("已存操作 #1",self.ask("申请释放模型"))
        self.assertIn("待确认",self.ask("修复历史"))
        item = self.db.by_id(1)
        self.assertIn("可用内存增加但",self.ask("修复反馈 #1：无改善"))
        self.assertIn("无改善",self.ask("查看记录 #1"))
        self.assertNotIn("待确认",self.ask("修复历史"))
        self.assertIn("核对",self.ask("修复反馈 #1：更严重"))
        self.assertEqual(self.db.by_id(1)["body"],item["body"])
        self.assertEqual(self.db.by_id(1)["solution"],"更严重")
        self.assertEqual(len(self.host.changes),1)
        self.confirm.assert_called_once()

    def test_reject_feedback_for_other_records(self):
        self.db.add("诊断","卡顿",{"summary":"diagnosis"})
        self.db.add("操作","平衡电源",{"summary":"legacy"})
        for i in (1,2,3):
            self.assertIn("未找到",self.ask(f"修复反馈 #{i}：已改善"))
        self.assertIsNone(self.db.by_id(1)["solution"])
        self.assertIsNone(self.db.by_id(2)["solution"])

    def test_feedback_must_be_explicit(self):
        self.ask("开启知机记忆")
        self.ask("申请平衡电源")
        for q in ("修复反馈 #1：已改善？","知机演示：修复反馈 #1：无改善",
                  "修复反馈 #1：申请撤销","修复反馈 #1：已改善并申请撤销"):
            self.assertIn("未保存",self.ask(q))
        self.assertIsNone(self.db.by_id(1)["solution"])
        self.assertIn("体感改善",self.ask("修复反馈 #1：已改善"))
        self.assertEqual(len(self.host.changes),1)

    def test_archive_error_preserves_report(self):
        with patch.object(self.db,"add",side_effect=OSError()):
            out = self.ask("申请释放模型")
        self.assertIn("+2.00 GiB",out)
        self.assertIn("未能确认写入",out)
        self.assertEqual(len(self.host.changes),1)


if __name__ == "__main__":
    main()
