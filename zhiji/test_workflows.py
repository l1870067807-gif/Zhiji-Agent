"""Tests use a memory-only host. Never change the real power plan or local model."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1]/"rag")]
from zhiji import advisor, diagnosis, health_probe, repairs, workflows
from zhiji.function_calling import HANDLERS

HIGH = next(plan for plan,label in repairs.PLANS.items() if label=="高性能")
PRICE = dict(ram32=500,ram64=1100,ssd1=550,gpu=1800)


class AdvisorTests(TestCase):
    def setUp(self):
        self.profile = dict(board=[dict(Product=advisor.BOARD)],cpu=[],gpu=[],disks=[],os=[],
            memory=[dict(Capacity=str(8*2**30),SMBIOSMemoryType=26)]*2)

    def test_budget_formats(self):
        for q,v in [("预算2,000元",2000),("16G，预算2k",2000),("上限0.5万",5000),
                    ("1000块",1000),("我有16GB内存",None),("预算2000",2000)]:
            self.assertEqual(advisor.budget(q),v)

    @patch.object(advisor,"reference",return_value="厂商资料")
    def test_plan(self,ref):
        out=advisor.plan("游戏和本地模型AI，预算2000元",self.profile,PRICE)
        self.assertIn("超出 300 元",out)
        self.assertIn("估算剩 2 槽",out)
        self.assertIn("非实时报价",out)

    @patch.object(advisor,"reference",return_value="")
    def test_wrong_board(self,ref):
        self.profile["board"]=[dict(Product=advisor.BOARD+" WiFi")]
        out=advisor.plan("预算200元 升级内存",self.profile,PRICE)
        self.assertNotIn("估算剩",out)
        self.assertIn("暂不购买",out)
        ref.assert_not_called()

    @patch.object(advisor,"reference",return_value="厂商资料")
    def test_incompatible_and_limit(self,ref):
        out=advisor.plan("换成64GB DDR5内存，预算900元",self.profile,PRICE)
        self.assertIn("排除 DDR5",out)
        self.assertIn("超出 200 元",out)

    @patch.object(advisor,"reference",return_value="")
    def test_missing_fields(self,ref):
        out=advisor.plan("想升级",self.profile,PRICE)
        self.assertIn("主要用途",out)
        self.assertIn("预算",out)


class DiagnosisTests(TestCase):
    def test_filter_source_and_redact(self):
        raw = """<Events><Event xmlns="urn:test"><System><Provider Name="disk"/>
          <EventID>153</EventID><TimeCreated SystemTime="2026-01-01T00:00:00Z"/></System>
          <EventData>private</EventData></Event>
          <Event><System><Provider Name="other"/><EventID>41</EventID></System></Event></Events>"""
        result=health_probe.event_summary(raw)
        self.assertEqual(list(result["counts"]),["磁盘重试 153"])
        self.assertNotIn("private",str(result))

    def test_partial_failure(self):
        out=diagnosis.explain("排查",{},None,"未读到")
        self.assertIn("未读到",out)
        self.assertNotIn("健康摘要：正常",out)

    @patch.object(advisor,"reference",return_value="请复核")
    def test_disk_risk_before_tuning(self,ref):
        out=diagnosis.explain("排查",{"disks":[1],"volumes":[["E",2,98]]},None,"节能")
        self.assertLess(out.index("优先备份"),out.index("腾空间"))
        self.assertIn("预览平衡电源",out)


class Fake:
    def sample(self):
        return None
    def __init__(self):
        self.state = {"model":"text","power":HIGH}
        self.changes = []
    def exclusive(self,action):
        return nullcontext()
    def read(self,action):
        return self.state[action]
    def identity(self,action):
        return None
    def change(self,action,value):
        self.state[action]=value
        self.changes.append((action,value))


class ApprovalTests(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.host=Fake()
        self.ask=Mock(return_value=True)
        self.manager=repairs.Repairs(self.host, self.temp.name,self.ask)

    def route(self,q):
        return workflows.route([dict(role="user",content=q)],self.manager)

    def test_no_model_registration(self):
        self.assertEqual(set(HANDLERS),{"get_pc_profile","get_memory_status","get_performance"})

    def test_never_approve_by_history_or_quoted_text(self):
        for q in ["申请平衡电源？","预览平衡电源","知机演示：申请释放模型","我同意","申请执行命令","查看权限","帮我关闭进程","申请平衡电源\n同意"]:
            self.route(q)
        workflows.route([dict(role="user",content="申请平衡电源"),dict(role="assistant",content="申请平衡电源")],self.manager)
        self.ask.assert_not_called()
        self.assertFalse(self.host.changes)

    def test_cancel(self):
        self.ask.return_value=False
        self.assertIn("取消",self.route("申请平衡电源"))
        self.assertFalse(self.host.changes)
        self.assertIn("已取消",self.route("操作记录"))

    def test_timed_out_or_wrong_message(self):
        with patch.object(repairs.subprocess,"run",side_effect=subprocess.TimeoutExpired("test",1)):
            self.assertFalse(repairs.confirm("test"))
        with patch.object(repairs.subprocess,"run",return_value=Mock(returncode=0,stdout=b"OK")):
            self.assertFalse(repairs.confirm("test"))

    def test_approved_power_and_undo(self):
        self.assertIn("复查",self.route("申请平衡电源"))
        self.assertEqual(self.host.state["power"],repairs.BALANCED)
        self.assertIn("复查",self.route("申请撤销"))
        self.assertEqual(self.host.state["power"],HIGH)
        self.assertIn("没有可撤销",self.route("申请撤销"))
        self.assertEqual(self.ask.call_count,2)

    def test_model_and_undo(self):
        self.route("申请释放模型")
        self.assertEqual(self.host.state["model"],"off")
        self.route("申请撤销")
        self.assertEqual(self.host.state["model"],"text")

    def test_state_changed_after_confirmation(self):
        def changed(_):
            self.host.state["power"]=repairs.BALANCED
            return True
        self.ask.side_effect=changed
        self.assertIn("状态已改变", self.route("申请平衡电源"))
        self.assertFalse(self.host.changes)

    def test_concurrent(self):
        with self.manager.lock:
            self.assertIn("重复申请",self.route("申请平衡电源"))
        self.ask.assert_not_called()

    def test_failure_rollback(self):
        real=self.host.change
        def fail_once(action,target):
            real(action,target)
            if len(self.host.changes)==1:
                raise OSError()
        self.host.change=fail_once
        self.assertIn("已核实原状态",self.route("申请平衡电源"))
        self.assertEqual(self.host.state["power"],HIGH)
        self.assertEqual(len(self.host.changes),2)

    def test_stale_undo(self):
        self.route("申请释放模型")
        self.host.state["model"]="vision"
        self.assertIn("停止撤销",self.route("申请撤销"))
        self.assertEqual(self.host.state["model"],"vision")


if __name__ == "__main__":
    main()
