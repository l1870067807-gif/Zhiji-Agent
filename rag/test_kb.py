"""Synthetic knowledge base. No private documents or model weights needed."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_kb import Knowledge, PET

class RetrievalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        (root/'知识库').mkdir()
        (root/PET).write_text(
            '示例\n\n# 桌宠本地千问服务\n桌宠的聊天接口端口为 18185，模型标识 qwen-pet。'
            '桌宠闲置 90 秒后释放显存。识图使用 Qwen3-VL。',encoding='utf8')
        cls.k = Knowledge(root)
        cls.k.refresh()

    def test_facts(self):
        for query, target in [
            ('桌宠聊天接口端口？','18185'),
            ('桌宠的模型标识是什么？','qwen-pet'),
            ('本地千问桌宠闲置后多久释放显存？','90 秒'),
            ('桌宠识图使用的模型？','Qwen3-VL'),
        ]:
            with self.subTest(query=query):
                docs = self.k.search(query)
                self.assertIn(target, ''.join(d['text'] for d in docs))
                if target=='18185':
                    self.assertNotIn('18182',str(docs))

    def test_chat(self):
        for q in ['你好呀','桌宠，给我讲个笑话','帮我写一首诗','今天天气怎么样','用 Python 写个冒泡排序','1+1等于几','我今天有点难过','你喜欢吃什么？']:
            with self.subTest(q=q):
                self.assertFalse(self.k.search(q))

    def test_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'知识库'
            folder.mkdir()
            (root/'other.txt').write_text('不应导入',encoding='utf8')
            (folder/'ignored.exe').write_text('不应导入',encoding='utf8')
            note=folder/'约定.md'
            note.write_text('# 借书\n青杉图书馆周日开馆时间为八点。',encoding='utf8')
            k=Knowledge(root)
            k.refresh()
            self.assertEqual(k.count,1)
            self.assertIn('八点',str(k.search('青杉图书馆周日开馆时间？',explicit=True)))
            note.write_text('青杉图书馆周日开馆时间改为九点半。',encoding='utf8')
            k.refresh()
            self.assertIn('九点半',str(k.search('青杉图书馆周日开馆时间？',explicit=True)))
            note.unlink()
            k.refresh()
            self.assertFalse(k.search('青杉图书馆何时开馆？',True))

if __name__ == '__main__':
    unittest.main()
