"""Render test-only Qt widgets offscreen. Never capture the user's desktop."""
import os
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QPushButton

SAMPLES = {
    "storage": ("安装程序", "无法继续安装", "驱动器 E: 上没有足够的可用空间。", "错误代码  0x80070070", "关闭"),
    "stop": ("Windows", "你的设备遇到问题，需要重启。", "正在收集错误信息，然后为你重新启动。", "停止代码: MEMORY_MANAGEMENT", "25% 完成"),
    "normal": ("照片管理", "导入完成", "成功导入 24 张照片。", "所有文件均已同步", "完成"),
    "python": ("Terminal", "Traceback (most recent call last):", "    import pandas", "ModuleNotFoundError: No module named 'pandas'", "Python 3"),
    "graphics": ("Graphics", "Rendering failed", "Direct3D: DXGI_ERROR_DEVICE_REMOVED", "Error code: 0x887A0005", "OK"),
}


def build(folder):
    app = QApplication.instance() or QApplication([])
    font = QFontDatabase.addApplicationFont(str(Path(os.environ["SystemRoot"])/"Fonts/msyh.ttc"))
    family = QFontDatabase.applicationFontFamilies(font)[0]
    folder.mkdir(exist_ok=True,parents=True)
    for key, lines in SAMPLES.items():
        win = QWidget()
        win.resize(940, 388)
        bg, fg, accent = ("#0861ba","#ffffff","#ffffff") if key=="stop" else (
            ("#19232c","#f6f7fe","#abe8f2") if key=="python" else ("#f6f8fc","#1a2638","#1753aa"))
        win.setStyleSheet(f"background:{bg};color:{fg};font-family:'{family}';")
        box = QVBoxLayout(win)
        box.setContentsMargins(34,22,34,22)
        for i, text in enumerate(lines):
            if i == 4 and key not in ("python","stop"):
                b=QPushButton(text)
                b.setFixedSize(128,44)
                b.setStyleSheet("background:#1753aa;color:white;font-size:18px;border-radius:6px")
                box.addWidget(b,alignment=Qt.AlignRight)
                continue
            lab = QLabel(text if i else text + "    /    知机教学样例")
            lab.setTextFormat(Qt.PlainText)
            color = accent if i in (1,3) else fg
            lab.setStyleSheet(f"font-size:{(18,32,26,28,22)[i]}px;color:{color};")
            box.addWidget(lab)
        win.ensurePolished()
        if not win.grab().save(str(folder/(key+".png"))):
            raise RuntimeError("Cannot save example")
        win.close()


if __name__=="__main__":
    build(Path(__file__).parent/"samples")
