"""Local, default-deny approval window. The parent supplies only a fixed preview."""
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QPushButton, QHBoxLayout


def ask(preview):
    app = QApplication.instance() or QApplication([])
    dialog = QDialog()
    dialog.setWindowTitle("知机 · 本机操作授权")
    dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    dialog.setFixedWidth(480)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(26,24,26,24)
    layout.setSpacing(15)
    title = QLabel("仅允许这一次操作？")
    title.setStyleSheet("font-size:21px;font-weight:600;")
    layout.addWidget(title)
    body = QLabel()
    body.setTextFormat(Qt.PlainText)
    body.setWordWrap(True)
    body.setText(preview)
    body.setStyleSheet("font-size:15px;")
    layout.addWidget(body)
    layout.addWidget(QLabel("30 秒后自动取消。若你没有主动申请，请取消。"))
    buttons = QHBoxLayout()
    cancel = QPushButton("取消")
    accept = QPushButton("确认执行一次")
    cancel.setDefault(True)
    cancel.setFocus()
    accept.setAutoDefault(False)
    cancel.clicked.connect(dialog.reject)
    accept.clicked.connect(dialog.accept)
    buttons.addWidget(cancel)
    buttons.addWidget(accept)
    layout.addLayout(buttons)
    QTimer.singleShot(30000, dialog.reject)
    return dialog.exec() == QDialog.Accepted


if __name__ == "__main__":
    if ask(sys.stdin.buffer.read(4096).decode("utf8")):
        sys.stdout.buffer.write(b"APPROVED")
