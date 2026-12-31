"""Workbench request boundaries, independent of a live service."""
from pathlib import Path
import sys
import tempfile
from unittest import TestCase,main
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zhiji import agent_client as app, advisor


class AgentTests(TestCase):
    def test_budget(self):
        for q,value in (("预算两千",2000),("一千五百元",1500),("我有一千五预算",1500),
                        ("预算一千零五",1005),("预算三千五",3500),("上限一万二",12000),
                        ("预算5000元",5000),("预算五千千",None),("我有十六个程序",None)):
            self.assertEqual(advisor.budget(q),value,q)

    def test_upgrade_context(self):
        q=app.route("升级顾问","两千","做本地AI")
        self.assertIn("本地AI",q)
        self.assertEqual(advisor.budget(q),2000)
        self.assertEqual(advisor.budget(app.route("升级顾问","3500","玩游戏")),3500)
        self.assertNotIn("游戏",app.route("升级顾问","重新开始","玩游戏"))

    def test_modes(self):
        self.assertEqual(app.route("工作台","电脑很卡"),"智能排查：电脑很卡")
        self.assertEqual(app.route("工作台","上次电脑很卡怎么解决的"),"上次电脑很卡怎么解决的")
        self.assertEqual(app.route("智能排查","蓝屏"),"智能排查：蓝屏")
        self.assertEqual(app.route("智能排查","性能体检"),"性能体检")
        self.assertEqual(app.route("知识库","申请释放模型"),"查知识库：申请释放模型")

    def test_repair_explicit(self):
        for page in ("升级顾问","智能排查","知识库"):
            self.assertNotEqual(app.route(page,"申请平衡电源"),"申请平衡电源")
        self.assertEqual(app.route("修复中心","预览撤销"),"预览撤销")

    def test_attach_image(self):
        msg=app.content("只看图",Path(__file__).parent/"samples/storage.png")
        self.assertTrue(msg[0]["text"].startswith("截图诊断"))
        self.assertTrue(msg[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("storage.png",str(msg))

    def test_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad=Path(tmp)/"bad.png"
            bad.write_bytes(b"not a picture")
            with self.assertRaises(ValueError):
                app.content("",bad)

    @patch.object(app,"request",side_effect=TimeoutError())
    @patch.object(app,"connect")
    def test_never_resend_after_timeout(self,connect,request):
        with self.assertRaises(TimeoutError):
            app.ask("申请释放模型")
        request.assert_called_once()

    @patch.object(app,"request")
    def test_mismatch(self,request):
        request.side_effect=[dict(service="pet-rag",pid=1),dict(service="pet-local",pid=2)]
        self.assertFalse(app.ready())

    @patch.object(app,"request")
    @patch.object(app,"connect")
    def test_context(self,connect,request):
        request.return_value={"choices":[{"message":{"content":"OK"}}]}
        old=[dict(role="user",content=str(i)) for i in range(12)]
        self.assertEqual(app.ask("test",history=old),"OK")
        msg=request.call_args.args[1]["messages"]
        self.assertEqual(len(msg),8)
        self.assertEqual(msg[-1]["content"],"test")
        self.assertEqual(msg[1]["content"],"6")
        app.ask("只看图",Path(__file__).parent/"samples/storage.png",old)
        self.assertEqual(len(request.call_args.args[1]["messages"]),2)

    def test_curated_paths(self):
        self.assertEqual(advisor._direct_reference("../state/last"),"")
        self.assertIn("DDR4",advisor._direct_reference(advisor.BOARD))


if __name__=="__main__":
    main()
