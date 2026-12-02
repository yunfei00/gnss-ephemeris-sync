from pathlib import Path
from datetime import datetime, timedelta, timezone
import threading
import queue
import json
from PySide6.QtCore import QTimer, QObject, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QWidget, QFormLayout, QLineEdit,
    QSpinBox, QCheckBox, QPushButton, QFileDialog, QPlainTextEdit, QLabel,
    QSystemTrayIcon, QMenu, QStyle, QMessageBox, QHBoxLayout, QVBoxLayout, QStackedWidget, QFrame, QGridLayout, QButtonGroup, QProgressBar, QScrollArea, QComboBox)
from app.config import Settings
from app.sync import sync

BEIJING = timezone(timedelta(hours=8))

def display_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")

STYLE = """
QWidget { font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 14px; color: #24364b; }
QWidget#workspace, QStackedWidget { background: #f3f6fa; }
QFrame#sidebar { background: #172b45; }
QLabel#brand { color: white; font-size: 17px; font-weight: 700; }
QLabel#heading { font-size: 27px; font-weight: 700; }
QLabel#muted { color: #64748b; }
QLabel#metric { font-size: 20px; font-weight: 600; }
QFrame#card { background: white; border: 1px solid #dce4ed; border-radius: 10px; }
QPushButton { background: white; border: 1px solid #cbd5e1; border-radius: 6px; padding: 9px 14px; }
QPushButton:hover { background: #eaf1fa; }
QPushButton:disabled { color: #94a3b8; background: #e9eef5; }
QPushButton#primary { background: #2563eb; color: white; border: none; font-weight: 600; }
QPushButton#primary:disabled { background: #94a3b8; }
QPushButton#nav { background: transparent; color: #cbd5e1; border: none; text-align: left; padding: 12px; }
QPushButton#nav:checked, QPushButton#nav:hover { background: #34577f; color: white; }
QLineEdit, QSpinBox, QPlainTextEdit { background: white; border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px; }
QProgressBar { background: #dce4ed; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; }
QProgressBar::chunk { background: #2563eb; border-radius: 4px; }
"""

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
        self.setObjectName("workspace")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(210)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(16,24,16,18)
        brand = QLabel("GNSS  /  星历管理")
        brand.setObjectName("brand")
        nav.addWidget(brand)
        nav.addSpacing(24)
        outer.addWidget(sidebar)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages,1)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        def page(title, subtitle):
            widget = QWidget()
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(30,24,30,24)
            layout.setSpacing(16)
            heading = QLabel(title)
            heading.setObjectName("heading")
            layout.addWidget(heading)
            sub = QLabel(subtitle)
            sub.setObjectName("muted")
            layout.addWidget(sub)
            index = self.pages.addWidget(widget)
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setCheckable(True)
            self.nav_group.addButton(button,index)
            button.clicked.connect(lambda checked=False,i=index:self.pages.setCurrentIndex(i))
            nav.addWidget(button)
            if index == 0:
                button.setChecked(True)
            return layout
        overview = page("运行总览","广播星历同步 · GPS 有效性 · 界面时间：北京时间 (UTC+8)")
        grid = QGridLayout()
        self.metrics = {}
        for i,(key,title) in enumerate([("gps","有效 GPS 卫星"),("last","最近成功同步"),("file","最新输出文件"),("next","下次自动同步")]):
            card = QFrame()
            card.setObjectName("card")
            layout = QVBoxLayout(card)
            label = QLabel(title)
            label.setObjectName("muted")
            value = QLabel("—")
            value.setObjectName("metric")
            value.setWordWrap(True)
            layout.addWidget(label)
            layout.addWidget(value)
            self.metrics[key] = value
            grid.addWidget(card,i//2,i%2)
        overview.addLayout(grid)
        self.status = QLabel("就绪")
        self.status.setWordWrap(True)
        overview.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0,1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        overview.addWidget(self.progress)
        actions = QHBoxLayout()
        self.run_button = QPushButton("立即同步")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self.start)
        actions.addWidget(self.run_button)
        stop = QPushButton("取消当前同步")
        stop.clicked.connect(self.cancel.set)
        actions.addWidget(stop)
        actions.addStretch()
        overview.addLayout(actions)
        self.recent = QPlainTextEdit()
        self.recent.setReadOnly(True)
        self.recent.document().setMaximumBlockCount(12)
        overview.addWidget(QLabel("最近运行记录"))
        overview.addWidget(self.recent,1)
        files = page("星历文件","原始数据、转换结果和最新有效文件")
        for folder,title in [("","保存根目录"),("raw","原始星历"),("processed","转换结果"),("latest","最新有效星历")]:
            button = QPushButton("打开 "+title)
            button.clicked.connect(lambda checked=False,p=folder:self.open_directory(p))
            files.addWidget(button)
        files.addStretch()
        logs_page = page("运行日志","查看同步过程与异常诊断 · 北京时间 (UTC+8)")
        settings_page = page("系统设置","数据源、存储位置与网络安全")
        panel = QFrame()
        panel.setObjectName("card")
        form = QFormLayout(panel)
        form.setSpacing(14)
        settings_page.addWidget(panel)
        settings_page.addStretch()
        network_page = page("网络与代理", "独立代理配置 · 不修改系统设置")
        network = QFormLayout()
        network_page.addLayout(network)
        self.proxy_mode = QComboBox()
        for label, value in [("自动检测","auto"),("自定义代理","custom"),("Windows 系统代理","system"),("环境变量代理","env"),("直接连接","direct")]:
            self.proxy_mode.addItem(label,value)
        self.proxy_mode.setCurrentIndex(max(0,self.proxy_mode.findData(self.settings.proxy_mode)))
        self.proxy_url = QLineEdit(self.settings.proxy_url)
        self.proxy_url.setPlaceholderText("http://host:8080")
        self.proxy_auth = QComboBox()
        for label,value in [("自动（Windows 集成认证）","auto"),("NTLM（当前用户）","ntlm"),("Basic（自定义代理）","basic")]:
            self.proxy_auth.addItem(label,value)
        self.proxy_auth.setCurrentIndex(max(0,self.proxy_auth.findData(self.settings.proxy_auth)))
        self.proxy_user = QLineEdit(self.settings.proxy_user)
        self.proxy_password = QLineEdit()
        self.proxy_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.proxy_password.setPlaceholderText("留空保留已保存凭据")
        self.allow_direct = QCheckBox("允许自动模式尝试直接连接")
        self.allow_direct.setChecked(self.settings.allow_direct)
        for label,widget in [("代理模式",self.proxy_mode),("自定义地址",self.proxy_url),("认证方式",self.proxy_auth),("用户名",self.proxy_user),("密码",self.proxy_password),("",self.allow_direct)]:
            network.addRow(label,widget)
        proxy_save = QPushButton("保存代理配置")
        proxy_save.clicked.connect(self.save)
        network.addRow(proxy_save)
        network_page.addStretch()
        nav.addStretch()
        exit_button = QPushButton("退出程序")
        exit_button.clicked.connect(self.quit)
        nav.addWidget(exit_button)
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
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.document().setMaximumBlockCount(1000)
        clear_logs = QPushButton("清除日志")
        clear_logs.clicked.connect(self.logs.clear)
        logs_page.addWidget(clear_logs)
        logs_page.addWidget(self.logs,1)
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon), self)
        menu = QMenu(self)
        menu.addAction("打开窗口", self.showNormal)
        menu.addAction("立即同步", self.start)
        menu.addAction("退出", self.quit)
        minimize = QPushButton("最小化到托盘")
        minimize.clicked.connect(self.hide)
        if QSystemTrayIcon.isSystemTrayAvailable():
            nav.insertWidget(nav.count()-1,minimize)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.setMinimumSize(900,650)
        self.resize(1120,760)
        self.setStyleSheet(STYLE)
        self.refresh_metrics()
        if self.settings.automatic and self.settings.url:
            QTimer.singleShot(0,self.start)

    def append_log(self, message):
        line = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")+" "+message
        self.logs.appendPlainText(line)
        self.recent.appendPlainText(line)

    def refresh_metrics(self):
        try:
            meta = json.loads((Path(self.directory.text())/'latest'/'manifest.json').read_text(encoding='utf-8'))
            self.metrics['gps'].setText(str(meta.get('recent_healthy_gps','—'))+' 颗（上次校验）')
            self.metrics['last'].setText(display_time(meta['synced_at']) if meta.get('synced_at') else '—')
            self.metrics['file'].setText(meta.get('rinex_filename','latest_gps.nav'))
        except (OSError, ValueError):
            for key in ('gps','last','file'):
                self.metrics[key].setText('—')

    def open_directory(self, folder=''):
        value = self.directory.text().strip()
        if not value:
            QMessageBox.warning(self, "提示", "请先设置保存目录")
            return
        try:
            path = Path(value).expanduser().resolve() / (folder if isinstance(folder,str) else '')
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
                self.interval.value(), self.verify.isChecked(), self.auto.isChecked(), self.retention.value(), self.ca.text().strip(), self.proxy_mode.currentData(), self.proxy_url.text().strip(), self.allow_direct.isChecked(), self.proxy_auth.currentData(), self.proxy_user.text().strip())
            from app.proxy import normalize
            self.settings.proxy_url = normalize(self.settings.proxy_url)
            if self.proxy_password.text():
                if not self.settings.proxy_url or not self.settings.proxy_user:
                    raise ValueError("请填写自定义代理地址和用户名")
                import keyring
                keyring.set_password("gnss-ephemeris-sync:"+self.settings.proxy_url, self.settings.proxy_user, self.proxy_password.text())
                self.proxy_password.clear()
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
            self.metrics["next"].setText((datetime.now(BEIJING)+timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S"))
        else:
            self.metrics["next"].setText("未启用")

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
        self.status.setText("同步中 · 下载及校验")
        self.progress.setRange(0,0)
        settings = self.settings
        messages, cancel = self.messages, self.cancel
        def log(message):
            if not cancel.is_set():
                messages.put(('log', str(message)))
        def work():
            try:
                log("SSL: "+("跳过证书验证" if not settings.verify else "自定义 CA" if settings.ca_path else "系统及默认 CA"))
                result = sync(settings.directory, settings.url, settings.tls_verify(), log, cancel.is_set, settings=settings)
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
        self.status.setText(("同步成功" if ok else "同步失败")+" · "+message)
        self.progress.setRange(0,1)
        self.progress.setValue(int(ok))
        self.refresh_metrics()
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
