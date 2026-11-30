"""Application-owned failure notices, covered by the global privacy filter."""
from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


class ProtectedNotice(QObject):
    requested = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dialog = QDialog()
        self.dialog.setWindowTitle("Easy-Tools · 受隐私保护的操作提示")
        self.dialog.resize(460, 220)
        layout = QVBoxLayout(self.dialog)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        card = QFrame(self.dialog)
        card.setObjectName("Card")
        clay = QVBoxLayout(card)
        clay.setContentsMargins(16, 14, 16, 14)
        self.header = QLabel("操作提示（隐私模式下不弹出系统托盘通知）", card)
        self.header.setObjectName("SectionTitle")
        clay.addWidget(self.header)
        self.text = QLabel(card)
        self.text.setTextFormat(Qt.PlainText)
        self.text.setWordWrap(True)
        clay.addWidget(self.text, 1)
        layout.addWidget(card, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("知道了", self.dialog)
        close.setObjectName("PrimaryButton")
        close.clicked.connect(self.dialog.close)
        row.addWidget(close)
        layout.addLayout(row)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dialog.close)
        self.dialog.finished.connect(lambda _: self.text.clear())
        self.requested.connect(self.show, Qt.QueuedConnection)

    @Slot(str, str)
    def show(self, level, message):
        self.text.setText(str(message)[:2000])
        self.dialog.show()
        self.dialog.raise_()
        self.timer.start(60000)
