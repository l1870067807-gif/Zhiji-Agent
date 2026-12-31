"""Two fresh Python processes share an isolated demo database, never the user's profile."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"rag")]
from zhiji import memory_store, pc_memory


def write_demo(store):
    print(pc_memory.command(store, "设置升级偏好：预算2000元，用途游戏和本地AI", lambda _:False))
    store.update(mode="auto")
    pc_memory.record_diagnosis(store,"蓝屏",{},None,"平衡")
    print(pc_memory.command(store,"记录解决 #1：回退驱动后恢复（示例）",lambda _:False))


def verify_demo(store):
    answer = pc_memory.recall(store,"上次蓝屏怎么解决的？")
    assert "回退驱动" in answer
    print(answer)
    original = pc_memory.overview(store)
    print(original)
    print(pc_memory.upgrade(store,"按我的偏好推荐升级").splitlines()[0])
    print("本轮改用 800 元。")
    reply = pc_memory.upgrade(store,"这次预算800元升级内存")
    assert "预算上限 800 元" in reply
    assert store.prefs()["budget"]=="2000"
    print("本轮按 800 元计算，长期预算仍为 2000 元。")


if __name__ == "__main__":
    base = ROOT/".tmp"
    if len(sys.argv)==1:
        base.mkdir(exist_ok=True,parents=True)
        with tempfile.TemporaryDirectory(dir=base,prefix="memory-demo-") as folder:
            for action in ("write","verify"):
                subprocess.run([sys.executable,"-I","-B","-X","utf8",__file__,action,folder],check=True)
    else:
        folder=Path(sys.argv[2]).resolve()
        if folder.parent!=base.resolve() or not folder.name.startswith("memory-demo-"):
            raise ValueError("Only dedicated demo folders are allowed")
        demo=memory_store.Store(folder)
        (write_demo if sys.argv[1]=="write" else verify_demo)(demo)
