from pathlib import Path
from datetime import datetime, timedelta
import threading
import queue
from PySide6.QtCore import QTimer, QObject, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QWidget, QFormLayout, QLineEdit,
    QSpinBox, QCheckBox, QPushButton, QFileDialog, QPlainTextEdit, QLabel,
    QSystemTrayIcon, QMenu, QStyle, QMessageBox, QHBoxLayout)
from app.config import Settings
from app.sync import sync

class Events(QObject):
    log = Signal(str)
    done = Signal(bool, str)

class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GNSS 星历自动同步工具")
        self.settings = Settings.load()
        self.messages = queue.Queue()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.drain_messages)
        self.poll.start(100)
        self.cancel = threading.Event()
        self.worker = None
        self.quitting = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        form = QFormLayout(self)
        self.url = QLineEdit(self.settings.url)
        self.directory = QLineEdit(self.settings.directory)
        self.interval = QSpinBox()
        self.interval.setRange(5,1440)
        self.interval.setValue(self.settings.interval)
        self.verify = QCheckBox()
        self.verify.setChecked(self.settings.verify)
        self.auto = QCheckBox()
        self.auto.setChecked(self.settings.automatic)
        self.retention = QSpinBox()
        self.retention.setRange(1,365)
        self.retention.setValue(self.settings.retention_days)
        form.addRow("星历文件 URL", self.url)
        directory_row = QHBoxLayout()
        directory_row.addWidget(self.directory, 1)
        browse = QPushButton("选择目录")
        browse.clicked.connect(self.browse)
        directory_row.addWidget(browse)
        open_dir = QPushButton("打开目录")
        open_dir.clicked.connect(self.open_directory)
        directory_row.addWidget(open_dir)
        form.addRow("保存目录", directory_row)
        form.addRow("同步周期（分钟）", self.interval)
        form.addRow("验证 SSL 证书", self.verify)
        self.ca = QLineEdit(self.settings.ca_path)
        form.addRow("公司 CA PEM 证书", self.ca)
        ca_button = QPushButton("选择 CA 证书")
        ca_button.clicked.connect(self.select_ca)
        form.addRow(ca_button)
        self.verify.toggled.connect(self.ca.setEnabled)
        self.verify.toggled.connect(ca_button.setEnabled)
        self.ca.setEnabled(self.verify.isChecked())
        ca_button.setEnabled(self.verify.isChecked())
        form.addRow("自动同步", self.auto)
        form.addRow("历史保留（天）", self.retention)
        save = QPushButton("保存配置")
        save.clicked.connect(self.save)
        form.addRow(save)
        self.run_button = QPushButton("立即同步")
        self.run_button.clicked.connect(self.start)
        form.addRow(self.run_button)
        stop = QPushButton("取消当前同步")
        stop.clicked.connect(self.cancel.set)
        form.addRow(stop)
        exit_button = QPushButton("退出程序")
        exit_button.clicked.connect(self.quit)
        form.addRow(exit_button)
        self.status = QLabel("就绪")
        form.addRow(self.status)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.document().setMaximumBlockCount(1000)
        clear_logs = QPushButton("清除日志")
        clear_logs.clicked.connect(self.logs.clear)
        form.addRow(clear_logs)
        form.addRow(self.logs)
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon), self)
        menu = QMenu(self)
        menu.addAction("打开窗口", self.showNormal)
        menu.addAction("立即同步", self.start)
        menu.addAction("退出", self.quit)
        minimize = QPushButton("最小化到托盘")
        minimize.clicked.connect(self.hide)
        if QSystemTrayIcon.isSystemTrayAvailable():
            form.addRow(minimize)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.resize(680,500)
        if self.settings.automatic and self.settings.url:
            QTimer.singleShot(0,self.start)

    def append_log(self, message):
        self.logs.appendPlainText(datetime.now().isoformat(timespec="seconds")+" "+message)

    def open_directory(self):
        value = self.directory.text().strip()
        if not value:
            QMessageBox.warning(self, "提示", "请先设置保存目录")
            return
        try:
            path = Path(value).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise RuntimeError("无法打开目录")
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, "打开目录失败", str(exc))

    def browse(self):
        path = QFileDialog.getExistingDirectory(self,"选择星历目录",self.directory.text())
        if path:
            self.directory.setText(path)

    def select_ca(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 CA 证书", self.ca.text(), "Certificates (*.pem *.crt *.cer);;All files (*)")
        if path:
            self.ca.setText(path)

    def save(self):
        try:
            self.settings = Settings(self.directory.text().strip(), self.url.text().strip(),
                self.interval.value(), self.verify.isChecked(), self.auto.isChecked(), self.retention.value(), self.ca.text().strip())
            self.settings.tls_verify()
            self.settings.save()
            self.schedule()
            return True
        except Exception as exc:
            QMessageBox.warning(self,"配置错误",str(exc))
            return False

    def schedule(self, retry=False):
        self.timer.stop()
        if self.settings.automatic and self.settings.url and not self.quitting:
            minutes = min(5,self.settings.interval) if retry else self.settings.interval
            self.timer.start(minutes*60000)
            self.status.setText("下次同步："+(datetime.now()+timedelta(minutes=minutes)).isoformat(timespec="seconds"))

    def start(self):
        if self.worker is not None or self.quitting:
            return
        if not self.save():
            return
        if not self.settings.url or not self.settings.directory:
            self.status.setText("请填写星历 URL 和目录")
            return
        self.timer.stop()
        self.cancel.clear()
        self.run_button.setEnabled(False)
        self.status.setText("同步中")
        settings = self.settings
        messages, cancel = self.messages, self.cancel
        def log(message):
            if not cancel.is_set():
                messages.put(('log', str(message)))
        def work():
            try:
                log("SSL: "+("跳过证书验证" if not settings.verify else "自定义 CA" if settings.ca_path else "系统及默认 CA"))
                result = sync(settings.directory, settings.url, settings.tls_verify(), log, cancel.is_set)
                cutoff = datetime.now().timestamp()-settings.retention_days*86400
                for path in (Path(settings.directory)/"history").glob("*.nav"):
                    if path.is_file() and path.stat().st_mtime < cutoff:
                        path.unlink()
                messages.put(("done", True, result))
            except Exception as exc:
                messages.put(("done", False, str(exc)))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def drain_messages(self):
        if self.quitting:
            return
        for _ in range(200):
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if item[0] == 'log':
                self.append_log(item[1])
            else:
                self.finished(item[1], item[2])

    def finished(self, ok, message):
        self.worker = None
        self.run_button.setEnabled(True)
        self.append_log(message)
        self.status.setText(message)
        if self.quitting:
            QApplication.instance().quit()
        else:
            self.schedule(not ok and not self.cancel.is_set())

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        self.poll.stop()
        self.timer.stop()
        self.cancel.set()
        self.tray.hide()
        self.hide()
        QApplication.instance().quit()

    def closeEvent(self,event):
        event.accept()
        self.quit()

def run_gui():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(True)
    window = Window()
    window.show()
    return app.exec()
