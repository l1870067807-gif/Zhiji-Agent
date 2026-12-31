"""Native UI for the local Zhiji gateway. No browser, remote assets or session files."""
from collections import deque
from html import escape
from pathlib import Path
import os
import sys
import time
import psutil
from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal, QThread
from PySide6.QtGui import (QColor, QPen, QPainter, QPainterPath, QLinearGradient,
                           QIcon, QPixmap, QFont, QTextCursor, QDesktopServices)
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QApplication,QMainWindow,QFrame,QWidget,QLabel,QPushButton,
    QVBoxLayout,QHBoxLayout,QGridLayout,QLineEdit,QTextBrowser,QStackedWidget,QFileDialog,
    QMessageBox,QSizePolicy,QDialog)
from . import agent_client as client

PAGES = {
    "工作台": ("今天想检查什么？","输入电脑问题，或从下面的常用任务开始。","例如：最近打开软件很慢，帮我排查一下",
         [("本机配置","查看处理器、显卡、内存和主板","查看本机配置"),
          ("性能体检","采样 3 秒，找出资源占用高的进程","性能体检"),
          ("智能排查","根据当前读数，逐步追查卡顿","智能排查：电脑现在很卡"),
          ("截图诊断","选择一张报错截图，本地识别","@image")]),
    "智能排查": ("描述遇到的问题","千问每轮选择一项只读检查，最多三项。你也可以上传报错截图。","例如：昨天玩游戏时黑屏，今天又重启了",
         [("运行卡顿","采样实时负载并按需继续","智能排查：电脑有点卡顿"),
          ("蓝屏重启","先找近期异常关机和错误检查","智能排查：昨天突然蓝屏重启"),
          ("空间不足","检查存储健康和分区余量","智能排查：安装提示磁盘空间不足"),
          ("综合诊断","固定流程，采集事件、磁盘和负载","故障诊断")]),
    "升级顾问": ("预算多少，主要做什么？","按本机配置核对升级方向。价格取自本地估算表，请以下单时的报价为准。","例如：预算 2000 元，主要做本地 AI 和剪辑",
         [("游戏体验","优先分析显卡和内存需求","~玩游戏，预算"),
          ("本地 AI","对照内存容量与模型需求","~本地AI推理，预算"),
          ("开发办公","多开、编程与虚拟机","~编程多开，预算"),
          ("存储扩容","评估增配固态硬盘","~升级固态硬盘，预算")]),
    "修复中心": ("先预览，再决定是否执行","实际修改需要单独发送申请，并在本机弹窗确认。默认取消。","输入独立指令，例如：权限管理",
         [("释放模型","预览释放闲置模型的影响","预览释放模型"),
          ("平衡电源","预览电源计划切换","预览平衡电源"),
          ("撤销操作","核对最近一次可撤销的目标","预览撤销"),
          ("修复验证演示","用模拟读数体验效果判定","修复验证演示")]),
    "本机记忆": ("管理本机长期记忆","按需开启自动记录。此处的档案与本机桌宠共用。","例如：设置升级偏好：预算2000元，用途游戏",
         [("我的档案","查看偏好与记录数量","查看知机记忆"),
          ("诊断历史","回顾问题与解决办法","诊断历史"),
          ("修复历史","对比验证结果和使用反馈","修复历史"),
          ("记忆设置","查看保存与清除指令","知机记忆帮助")]),
    "知识库": ("查找本地资料","从本机知识库检索资料，回答附带命中来源。","输入要在本地知识库查找的问题",
         [("知识库状态","查看资料和片段数量","知识库状态"),
          ("识图模型","从使用指南查找模型","查知识库：桌宠使用哪个模型识别截图？"),
          ("空闲卸载","了解模型释放策略","查知识库：桌宠空闲多久卸载模型？"),
          ("管理文档","打开知识库目录，放入资料","@folder")])
}

STYLE = """
QMainWindow, QWidget#main {background:#f3f6fa;}
QWidget {font-family:'Microsoft YaHei UI';color:#162e41;font-size:14px;}
QLabel {background:transparent;}
QFrame#side {background:#122938;}
QFrame#card,QFrame#dialog {background:white;border:1px solid #dfe7ed;border-radius:16px;}
QPushButton {border:0;background:transparent;padding:8px 12px;text-align:left;border-radius:8px;color:#446174;}
QPushButton:hover {background:#e9f1f5;color:#113849;}
QPushButton:disabled {color:#91a6af;}
QPushButton#nav {color:#b9cbd4;font-size:15px;padding:13px 14px;}
QPushButton#nav:hover {background:#223d4c;}
QPushButton#nav:checked {background:#20525a;color:#befff0;font-weight:600;}
QFrame#choice {background:#f8fafc;border:1px solid #e3ebf0;border-radius:12px;}
QFrame#choice:hover {background:#effaf7;border:1px solid #8bcfc4;}
QFrame#box {background:#f7f9fc;border:1px solid #d8e4eb;border-radius:13px;}
QLineEdit {background:transparent;border:0;font-size:15px;selection-background-color:#138877;}
QPushButton#send {background:#087d70;color:white;font-weight:600;padding:11px 21px;}
QPushButton#send:hover {background:#08695f;}
QPushButton#send:disabled {background:#accecb;}
QPushButton#chip {background:#eef5f6;color:#32626a;font-size:13px;padding:6px 10px;}
QPushButton#chip:hover {background:#dbeeed;}
QTextBrowser {border:0;background:white;selection-background-color:#168775;}
QScrollBar:vertical {background:#f3f7fa;width:7px;}
QScrollBar::handle:vertical {background:#b6c8d3;border-radius:3px;min-height:30px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0px;}
QToolTip {background:#163746;color:white;padding:5px;}
"""

def layout(widget=None, vertical=False, margins=(0,0,0,0), gap=0):
    row = (QVBoxLayout if vertical else QHBoxLayout)(widget)
    row.setContentsMargins(*margins)
    row.setSpacing(gap)
    return row


def label(text,size=14,color="#183448",weight=400):
    w=QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet(f"font-size:{size}px;color:{color};font-weight:{weight}")
    return w


def button(text,fn,style=""):
    b=QPushButton(text)
    b.setObjectName(style)
    b.clicked.connect(lambda _:fn())
    b.setCursor(Qt.PointingHandCursor)
    return b


def icon(kind, color="#0c8475", background=None, size=32):
    px=QPixmap(size*2,size*2)
    px.fill(Qt.transparent)
    p=QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size/12,size/12)
    if background:
        p.setBrush(QColor(background))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0,0,24,24),6,6)
        p.translate(3,3)
        p.scale(.75,.75)
    p.setPen(QPen(QColor(color),1.8,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    def line(*values):
        path=QPainterPath(QPointF(*values[:2]))
        for i in range(2,len(values),2):
            path.lineTo(*values[i:i+2])
        p.drawPath(path)
    def rect(x,y,w,h):
        p.drawRoundedRect(QRectF(x,y,w,h),1.5,1.5)
    if kind==0:
        for x in (3,13):
            for y in (3,13):
                rect(x,y,7,7)
    elif kind==1:
        line(1,12,6,12,9,4,14,20,17,12,23,12)
    elif kind==2:
        line(3,18,10,11,14,15,21,6)
        line(14,6,21,6,21,13)
    elif kind==3:
        line(12,2,21,6,20,14,17,19,12,22,7,19,4,14,3,6,12,2)
        line(8,12,11,15,16,9)
    elif kind==4:
        p.drawEllipse(QRectF(3,3,18,18))
        line(12,7,12,12,16,14)
    elif kind==5:
        rect(3,4,18,16)
        line(12,4,12,20)
        line(6,9,9,9)
    elif kind==6:
        rect(2,3,20,14)
        line(12,17,12,21)
        line(8,21,16,21)
    else:
        rect(2,3,20,18)
        line(3,18,9,12,14,17,18,13,21,16)
        p.drawEllipse(QRectF(14,7,3,3))
    p.end()
    px.setDevicePixelRatio(2)
    return px


class Trend(QWidget):
    def __init__(self,color,bar):
        super().__init__()
        self.values=deque(maxlen=36)
        self.color=color
        self.bar=bar
        self.setMinimumWidth(70)
        self.setFixedHeight(41)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)

    def paintEvent(self,event):
        if not self.values:
            return
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w,h=self.width()-2,self.height()-4
        color=QColor(self.color)
        if self.bar:
            p.setPen(Qt.NoPen)
            for i in range(16):
                p.setBrush(color if i < round(self.values[-1]*.16) else QColor("#e4edf3"))
                p.drawRoundedRect(QRectF(i*w/16,10,w/16-1.8,22),1,1)
        else:
            path=QPainterPath()
            for i,v in enumerate(self.values):
                x=w*i/max(1,len(self.values)-1)+1
                y=2+h*(1-v/100)
                if i==0:
                    path.moveTo(x,y)
                else:
                    path.lineTo(x,y)
            p.setPen(QPen(color,2))
            p.drawPath(path)
            p.drawPoint(QPointF(x,y))
            path.lineTo(w+1,h+2)
            path.lineTo(1,h+2)
            grad=QLinearGradient(0,0,0,h+2)
            color.setAlpha(80)
            grad.setColorAt(0,color)
            color.setAlpha(4)
            grad.setColorAt(1,color)
            p.fillPath(path,grad)
        p.end()


class Metric(QFrame):
    def __init__(self,name,color,bar=False):
        super().__init__()
        self.setObjectName("card")
        row=layout(self,margins=(17,12,16,12),gap=10)
        numbers=layout(vertical=True,gap=2)
        numbers.addWidget(label(name,13,"#607888"))
        self.value=label("—",23,weight=600)
        self.note=label("等待采样",12,"#718696")
        numbers.addWidget(self.value)
        numbers.addWidget(self.note)
        row.addLayout(numbers)
        self.trend=Trend(color,bar)
        row.addWidget(self.trend,1)

    def show_value(self,percent,note):
        self.value.setText(f"{percent:.1f}%")
        self.note.setText(note)
        self.trend.values.append(percent)
        self.trend.update()


class Choice(QFrame):
    chosen=Signal(str)

    def __init__(self,title,desc,task,index):
        super().__init__()
        self.setObjectName("choice")
        self.task=task
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        row=layout(self,margins=(15,9,15,9),gap=12)
        sym=QLabel()
        sym.setPixmap(icon(index,"#14796c","#daf2eb",36))
        row.addWidget(sym)
        words=layout(vertical=True,gap=3)
        words.addWidget(label(title,15,weight=600))
        words.addWidget(label(desc,12,"#5f7889"))
        row.addLayout(words,1)
        row.addWidget(label("›",21,"#85a2b2"))
        self.setMinimumHeight(68)

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.chosen.emit(self.task)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space):
            self.chosen.emit(self.task)


class Job(QThread):
    done=Signal(bool,str)

    def __init__(self,job,parent):
        super().__init__(parent)
        self.job=job

    def run(self):
        try:
            self.done.emit(True,str(self.job()))
        except RuntimeError as exc:
            self.done.emit(False,str(exc))
        except ValueError:
            self.done.emit(False,"请检查图片格式、文件大小或本地服务返回的数据。")
        except Exception:
            self.done.emit(False,"无法完成本地请求，请检查服务或附件。如已申请修复，请先核对操作记录。")


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("知机 · 本地电脑助手")
        self.setWindowIcon(QIcon(icon(1,"#143d42","#65e2c9",64)))
        self.resize(1110,760)
        self.setMinimumSize(970,670)
        self.job=None
        self.attachment=None
        self.nav={}
        self.page=""
        self.online=False
        base=QWidget()
        base.setObjectName("main")
        self.setCentralWidget(base)
        root=layout(base)
        side=QFrame()
        side.setObjectName("side")
        side.setFixedWidth(202)
        root.addWidget(side)
        menu=layout(side,True,(14,26,14,20),5)
        brand=layout(margins=(10,0,0,22),gap=11)
        mark=QLabel()
        mark.setPixmap(icon(1,"#12383c","#65e2c9",40))
        brand.addWidget(mark)
        brand.addWidget(label("知机",24,"#f9ffff",700))
        brand.addStretch()
        menu.addLayout(brand)
        for index,page in enumerate(PAGES):
            if index in (0,4):
                section=label("   电脑管理" if not index else "   数据与资料",12,"#91aab7")
                section.setContentsMargins(2,12,0,6)
                menu.addWidget(section)
            b=button("   "+page,lambda p=page:self.select(p),"nav")
            b.setCheckable(True)
            b.setIcon(QIcon(icon(index,"#95d8ce",size=20)))
            self.nav[page]=b
            menu.addWidget(b)
        menu.addStretch()
        guide=button("使用指南  ↗",self.guide)
        guide.setStyleSheet("QPushButton{color:#bfd4db;} QPushButton:hover{background:#294858;}")
        menu.addWidget(guide)
        menu.addWidget(label("   ────────────────",12,"#375060"))
        menu.addWidget(label("   Qwen3  ·  4B  /  VL",14,"#effdfa",600))
        menu.addWidget(label("   本地推理    ·    v1.0",12,"#95b4bd"))

        main=layout(vertical=True,margins=(28,21,28,18),gap=15)
        root.addLayout(main,1)
        head=layout()
        self.heading=label("",24,weight=700)
        head.addWidget(self.heading)
        head.addStretch()
        self.status=button("连接本地服务…",self.reconnect,"chip")
        self.status.setToolTip("点击检查本地连接")
        head.addWidget(self.status)
        main.addLayout(head)
        stats=layout(gap=13)
        self.metrics=[Metric("CPU 占用","#129483"),Metric("内存占用","#537cd6"),
                      Metric("系统盘已用","#cb8439",True)]
        for m in self.metrics:
            stats.addWidget(m,1)
        main.addLayout(stats)
        dialog=QFrame()
        dialog.setObjectName("dialog")
        main.addWidget(dialog,1)
        body=layout(dialog,True,(23,14,23,17),8)
        actions=layout(gap=4)
        actions.addWidget(label("知机助手",16,weight=600))
        actions.addStretch()
        self.copy=button("复制回答",self.copy_last)
        self.clear=button("新对话",lambda:self.select(self.page))
        actions.addWidget(self.copy)
        actions.addWidget(self.clear)
        body.addLayout(actions)

        self.stack=QStackedWidget()
        self.transcript=QTextBrowser()
        self.transcript.setOpenLinks(False)
        self.transcript.setOpenExternalLinks(False)
        self.stack.addWidget(self.transcript)
        body.addWidget(self.stack,1)
        self.chips=layout(gap=6)
        body.addLayout(self.chips)
        self.file=button("",self.detach,"chip")
        self.file.hide()
        body.addWidget(self.file)
        form=QFrame()
        form.setObjectName("box")
        inputs=layout(form,margins=(5,6,7,6),gap=6)
        self.pic=button("截图",self.attach)
        self.pic.setIcon(QIcon(icon(7,size=18)))
        self.pic.setToolTip("选择一张截图，在本地诊断。发送前请裁掉隐私信息。")
        inputs.addWidget(self.pic)
        self.input=QLineEdit()
        self.input.setMaxLength(180)
        self.input.returnPressed.connect(self.submit)
        inputs.addWidget(self.input,1)
        self.send=button("发送  ↗",self.submit,"send")
        inputs.addWidget(self.send)
        body.addWidget(form)
        self.foot=label("本地处理   ·   窗口不保存对话，知机记忆按设置单独管理",12,"#677f90")
        main.addWidget(self.foot)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.select("工作台")
        psutil.cpu_percent()
        QTimer.singleShot(250,self.tick)
        self.reconnect()

    def guide(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("知机 · 使用指南")
        dialog.resize(720,560)
        box=layout(dialog,True,(20,15,20,15),12)
        reader=QTextBrowser()
        reader.setOpenLinks(False)
        reader.setMarkdown((client.ROOT/"知机使用指南.md").read_text(encoding="utf8"))
        box.addWidget(reader)
        box.addWidget(button("打开项目目录  ↗",lambda:self.open_file(client.ROOT),"chip"))
        dialog.exec()

    def open_file(self,path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.information(self,"知机","请在项目目录打开 "+path.name)

    def tick(self):
        cpu=psutil.cpu_percent()
        mem=psutil.virtual_memory()
        disk=psutil.disk_usage(os.environ.get("SystemDrive","C:")+"\\")
        self.metrics[0].show_value(cpu,f"{psutil.cpu_count()} 个逻辑处理器")
        self.metrics[1].show_value(mem.percent,f"可用 {mem.available/2**30:.1f} GiB")
        self.metrics[2].show_value(disk.percent,f"可用 {disk.free/2**30:.1f} GiB")
        if self.job and self.job.isRunning():
            self.foot.setText(f"正在本机处理   ·   {int(time.monotonic()-self.started)} 秒   ·   首次加载模型可能需要稍等")
        elif self.online:
            self.foot.setText("本地处理   ·   窗口不保存对话，知机记忆按设置单独管理")

    def select(self,page):
        if self.job and self.job.isRunning():
            return
        self.page=page
        self.messages=[]
        self.pending=""
        self.heading.setText(page)
        self.transcript.clear()
        self.input.clear()
        self.copy.setEnabled(False)
        for name,b in self.nav.items():
            b.setChecked(name==page)
        self.detach()
        if self.stack.count()>1:
            old=self.stack.widget(1)
            self.stack.removeWidget(old)
            old.deleteLater()
        while self.chips.count():
            w=self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        intro=QWidget()
        self.stack.addWidget(intro)
        self.stack.setCurrentWidget(intro)
        box=layout(intro,True,(2,0,2,0),6)
        box.addStretch()
        title,desc,hint,choices=PAGES[page]
        self.input.setPlaceholderText(hint)
        box.addWidget(label(title,24,weight=600))
        box.addWidget(label(desc,14,"#647d8e"))
        box.addSpacing(10)
        grid=QGridLayout()
        grid.setContentsMargins(0,0,0,0)
        grid.setSpacing(11)
        for i,(name,description,task) in enumerate(choices):
            symbol=[6,1,0,7][i] if page=="工作台" else list(PAGES).index(page)
            c=Choice(name,description,task,symbol)
            c.chosen.connect(self.quick)
            grid.addWidget(c,i//2,i%2)
            self.chips.addWidget(button(name,lambda t=task:self.quick(t),"chip"))
        for i in range(2):
            grid.setColumnStretch(i,1)
        self.chips.addStretch()
        self.toggle_chips(False)
        box.addLayout(grid)
        box.addStretch()
        self.input.setFocus()

    def toggle_chips(self,visible):
        for i in range(self.chips.count()):
            b=self.chips.itemAt(i).widget()
            if b:
                b.setVisible(visible)

    def quick(self,task):
        if task=="@image":
            self.attach()
        elif task=="@folder":
            self.open_file(client.ROOT/"知识库")
        elif task.startswith("~"):
            self.pending=""
            self.input.setText(task[1:])
            self.input.setFocus()
        elif not self.attachment:
            self.submit(task)
        else:
            self.input.setFocus()

    def attach(self):
        name,_=QFileDialog.getOpenFileName(self,"选择报错截图","","图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if name:
            self.attachment=name
            self.file.setText("截图诊断    "+Path(name).name[:48]+"   ×  移除")
            self.file.show()
            self.input.setPlaceholderText("可补充报错背景，直接发送将结合本机诊断。输入“只看图”可跳过本机核对")
            self.input.setFocus()

    def detach(self):
        self.attachment=None
        self.file.hide()
        self.input.setPlaceholderText(PAGES[self.page][2])

    def copy_last(self):
        if self.messages:
            QApplication.clipboard().setText(self.messages[-1]["content"])
            self.copy.setText("已复制")
            QTimer.singleShot(1300,lambda:self.copy.setText("复制回答"))

    def lock(self,busy):
        for w in [*self.nav.values(),self.stack,self.input,self.pic,self.send,self.file,self.clear,self.status]:
            w.setEnabled(not busy)
        for i in range(self.chips.count()):
            w=self.chips.itemAt(i).widget()
            if w:
                w.setEnabled(not busy)
        self.copy.setEnabled(not busy and bool(self.messages))
        self.send.setText("处理中" if busy else "发送  ↗")

    def start(self,fn,handler):
        self.lock(True)
        self.started=time.monotonic()
        self.job=Job(fn,self)
        self.job.done.connect(handler)
        self.job.finished.connect(self.unlock)
        self.job.start()

    def unlock(self):
        self.job.deleteLater()
        self.job=None
        self.lock(False)
        self.input.setFocus()
        if self.online:
            self.foot.setText("本地处理   ·   窗口不保存对话，知机记忆按设置单独管理")

    def reconnect(self):
        self.start(client.connect,self.connected)

    def connected(self,ok,reply):
        self.online=ok
        self.status.setText("●   本地服务在线" if ok else "○   点击重新连接")
        if not ok:
            self.foot.setText(reply)

    def submit(self,preset=None):
        if self.job:
            return
        raw=preset or self.input.text().strip()
        image=self.attachment
        if not raw and not image:
            return
        q=raw if image or preset else client.route(self.page,raw,self.pending)
        if len(q)>180:
            self.input.setToolTip("内容超过当前任务的 180 字上限")
            QMessageBox.information(self,"知机","请缩短问题，或点“新对话”清除前一个条件。")
            return
        self.last_q=q
        self.pending=""
        self.input.clear()
        self.detach()
        self.stack.setCurrentWidget(self.transcript)
        self.toggle_chips(True)
        title=("［截图］" if image else "")+q
        self.append("你",title)
        history=self.messages[-6:] if self.page=="工作台" and not image else []
        self.start(lambda:client.ask(q,image,history), self.answer)

    def answer(self,ok,text):
        self.connected(ok,text)
        self.append("知机" if ok else "提示",text)
        if ok:
            self.messages.extend([{"role":"user","content":self.last_q},{"role":"assistant","content":text}])
            if self.page=="升级顾问" and ("请补充主要用途" in text or "请在问题里写明预算" in text):
                self.pending=self.last_q.removeprefix("升级建议，")
                self.input.setPlaceholderText("继续补充用途或预算，点“新对话”可重新开始")

    def append(self,who,text):
        if who=="你":
            self.anchor=max(0,int(self.transcript.document().size().height())-4)
        color="#087a6b" if who=="知机" else "#53738b"
        safe=escape(text).replace("\n","<br>")
        self.transcript.append(f'<p style="color:{color};font-weight:600;">{who}</p>'
                               f'<p style="line-height:145%;color:#19374b;">{safe}</p>')
        self.transcript.moveCursor(QTextCursor.End)
        bar=self.transcript.verticalScrollBar()
        bar.setValue(self.anchor if who!="你" else bar.maximum())

    def closeEvent(self,event):
        if self.job:
            self.foot.setText("请求正在执行，请等待完成后关闭。")
            event.ignore()
        else:
            super().closeEvent(event)


def main():
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    panel=Window()
    if "--check" in sys.argv:
        # Exercise native layouts and the real connection without showing a window.
        panel.setAttribute(Qt.WA_DontShowOnScreen)
        def verify():
            if panel.job:
                QTimer.singleShot(150,verify)
                return
            for page in PAGES:
                panel.select(page)
                if panel.grab().isNull():
                    app.exit(2)
                    return
            app.exit(0 if panel.online else 1)
        QTimer.singleShot(300,verify)
    panel.show()
    sys.exit(app.exec())
