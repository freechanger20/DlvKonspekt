"""Окно программы: перетащил фото, нажал одну кнопку."""
import os
import re
import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QSize, QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from . import __version__, llm, paths, pipeline

EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
CSS = """
QWidget{font-family:'Segoe UI',Arial;font-size:14px;color:#1f2933;background:#f7f8fa}
QListWidget{background:#fff;border:2px dashed #b8c2cc;border-radius:8px;padding:6px}
QLineEdit,QComboBox{background:#fff;border:1px solid #c5ced6;border-radius:5px;padding:6px}
QPushButton{background:#fff;border:1px solid #c5ced6;border-radius:5px;padding:7px 14px}
QPushButton:hover{background:#eef3f8} QPushButton:disabled{color:#9aa5b1;background:#eceff2}
QPushButton#go{background:#1d6fb8;color:#fff;border:none;font-size:16px;font-weight:600;padding:12px}
QPushButton#go:hover{background:#185f9e} QPushButton#go:disabled{background:#9db9d2}
QProgressBar{border:none;border-radius:4px;background:#dfe5ea;height:8px} QProgressBar::chunk{background:#1d6fb8;border-radius:4px}
"""


def natural(p):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", Path(p).name)]


class Photos(QListWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(120, 150))
        self.setGridSize(QSize(140, 185))
        self.setResizeMode(QListWidget.Adjust)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMovement(QListWidget.Static)
        self.setAcceptDrops(True)

    def add(self, files):
        have = set(self.files())
        for f in sorted(files, key=natural):
            if f in have or not f.lower().endswith(EXT):
                continue
            r = QImageReader(f)
            r.setAutoTransform(True)
            r.setScaledSize(r.size().scaled(240, 240, Qt.KeepAspectRatio))
            it = QListWidgetItem(QIcon(QPixmap.fromImage(r.read())), "")
            it.setData(Qt.UserRole, f)
            it.setToolTip(f)
            self.addItem(it)
        self.number()

    def number(self):
        for i in range(self.count()):
            self.item(i).setText(f"{i + 1}. {Path(self.item(i).data(Qt.UserRole)).name[:14]}")
        self.changed.emit()

    def files(self):
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]

    def drop_selected(self):
        for it in self.selectedItems():
            self.takeItem(self.row(it))
        self.number()

    def shift(self, d):
        r = self.currentRow()
        if r < 0 or not 0 <= r + d < self.count():
            return
        it = self.takeItem(r)
        self.insertItem(r + d, it)
        self.number()
        self.setCurrentRow(r + d)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        fs = []
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            fs += [str(x) for x in p.iterdir()] if p.is_dir() else [str(p)]
        self.add(fs)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.count():
            from PySide6.QtGui import QPainter
            p = QPainter(self.viewport())
            p.setPen(Qt.gray)
            p.drawText(self.viewport().rect(), Qt.AlignCenter, "Перетащите сюда фото страниц\nили нажмите «Добавить фото»")


class Work(QObject):
    progress = Signal(int, str)
    done = Signal(dict)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, job):
        super().__init__()
        self.job, self.flag = job, threading.Event()

    def run(self):
        try:
            self.done.emit(self.job(lambda a, b: self.progress.emit(a, b), self.flag.is_set) or {})
        except pipeline.Cancelled:
            self.failed.emit("")
        except Exception as e:
            (paths.data_dir() / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            self.failed.emit(str(e) or type(e).__name__)
        self.finished.emit()


class Win(QWidget):
    MODES = [("С моделью 4B (рекомендуется)", "4B"), ("С моделью 8B (точнее, но медленнее)", "8B"),
             ("Быстро, без модели", "")]
    LANGS = [("Язык: определить самому", "auto"), ("Украинский", "ukr"), ("Русский", "rus")]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"DlvKonspekt {__version__}")
        self.resize(860, 640)
        self.set = QSettings("Dlv", "DlvKonspekt")
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        self.out = self.set.value("out") or str(Path(docs) / "Конспекты")
        self.res = self.th = None
        self.ph = Photos()
        self.title = QLineEdit(placeholderText="Название конспекта (можно не заполнять)")
        self.mode, self.lang = QComboBox(), QComboBox()
        for t, v in self.MODES:
            self.mode.addItem(t, v)
        for t, v in self.LANGS:
            self.lang.addItem(t, v)
        self.mode.setCurrentIndex(int(self.set.value("mode", 0)))
        self.go = QPushButton("Создать конспект", objectName="go")
        self.bar, self.msg = QProgressBar(textVisible=False), QLabel(wordWrap=True)
        self.bar.hide()
        self.folder = QPushButton()
        self.b = {k: QPushButton(t) for k, t in dict(add="Добавить фото", up="◀", down="▶", rm="Убрать", clear="Очистить",
                  pdf="Открыть PDF", docx="Открыть Word", rep="Что проверить", dir="Папка").items()}
        top, opt, end = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        for k in ("add", "up", "down", "rm", "clear"):
            top.addWidget(self.b[k])
        top.addStretch()
        opt.addWidget(self.mode, 3)
        opt.addWidget(self.lang, 2)
        opt.addWidget(self.folder, 2)
        for k in ("pdf", "docx", "rep", "dir"):
            end.addWidget(self.b[k])
            self.b[k].setEnabled(False)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.ph, 1)
        lay.addWidget(self.title)
        for x in (opt,):
            lay.addLayout(x)
        for x in (self.go, self.bar, self.msg):
            lay.addWidget(x)
        lay.addLayout(end)
        self.b["add"].clicked.connect(self.pick)
        self.b["up"].clicked.connect(lambda: self.ph.shift(-1))
        self.b["down"].clicked.connect(lambda: self.ph.shift(1))
        self.b["rm"].clicked.connect(self.ph.drop_selected)
        self.b["clear"].clicked.connect(lambda: (self.ph.clear(), self.ph.number()))
        QShortcut(QKeySequence.Delete, self.ph, self.ph.drop_selected)
        for k, f in (("pdf", "pdf"), ("docx", "docx"), ("rep", "report")):
            self.b[k].clicked.connect(lambda _=0, f=f: self.open(self.res[f]))
        self.b["dir"].clicked.connect(lambda: self.open(self.out))
        self.folder.clicked.connect(self.pick_out)
        self.go.clicked.connect(self.start)
        self.ph.changed.connect(self.refresh)
        self.mode.currentIndexChanged.connect(lambda i: (self.set.setValue("mode", i), self.refresh()))
        self.refresh()

    def refresh(self):
        self.folder.setText("Сохранять в: " + Path(self.out).name)
        self.folder.setToolTip(self.out)
        if self.th:
            return
        m = self.mode.currentData()
        self.go.setEnabled(bool(self.ph.count()))
        if m and not llm.ready(m):
            self.msg.setText(f"Модель {m} ещё не скачана ({'2,5' if m == '4B' else '5'} ГБ). Скачается один раз при "
                             "первом запуске, дальше интернет не нужен.")
        elif not self.res:
            self.msg.setText("")

    def open(self, p):
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def pick(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Фото страниц", self.set.value("in", ""),
                                             "Фото (" + " ".join("*" + e for e in EXT) + ")")
        if fs:
            self.set.setValue("in", str(Path(fs[0]).parent))
            self.ph.add(fs)

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Куда сохранять", self.out)
        if d:
            self.out = d
            self.set.setValue("out", d)
            self.refresh()

    def start(self):
        if self.th:
            self.work.flag.set()
            self.go.setEnabled(False)
            self.msg.setText("Останавливаю…")
            return
        m, files = self.mode.currentData() or None, self.ph.files()
        title, lang, out = self.title.text(), self.lang.currentData(), self.out
        if m and not llm.ready(m):
            if paths.llama_server() is None:
                QMessageBox.warning(self, "DlvKonspekt", "В этой сборке нет модуля для модели, выберите режим «Быстро».")
                return
            if QMessageBox.question(self, "DlvKonspekt", f"Скачать модель {m} ({'2,5' if m == '4B' else '5'} ГБ) "
                                    "с huggingface.co? Это нужно один раз.") != QMessageBox.Yes:
                return

        def job(progress, stop):
            if m and not llm.ready(m):
                ok = llm.download(m, lambda a, t: progress(int(a * 100 / max(t, 1)),
                                  f"Скачиваю модель: {a / 1e9:.2f} из {t / 1e9:.2f} ГБ"), stop)
                if not ok:
                    raise pipeline.Cancelled
            return pipeline.make(files, out, title, lang, m, progress, stop)

        self.res = None
        for k in ("pdf", "docx", "rep", "dir"):
            self.b[k].setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        self.go.setText("Остановить")
        self.th, self.work = QThread(), Work(job)
        self.work.moveToThread(self.th)
        self.th.started.connect(self.work.run)
        self.work.progress.connect(self.on_progress)
        self.work.done.connect(self.on_done)
        self.work.failed.connect(self.on_fail)
        self.work.finished.connect(self.th.quit)
        self.th.finished.connect(self.on_end)
        self.th.start()

    def on_progress(self, a, t):
        self.bar.setValue(a)
        if not self.work.flag.is_set():
            self.msg.setText(t)

    def on_done(self, r):
        self.res = r
        n = len(r["doubts"])
        p = r["pages"]
        word = "страница" if p % 10 == 1 and p % 100 != 11 else \
            "страницы" if p % 10 in (2, 3, 4) and p % 100 not in (12, 13, 14) else "страниц"
        self.last = f"Готово: {p} {word}. " + (f"Проверить мест: {n}, они выделены жёлтым." if n else
                                               "Сомнительных мест не найдено.") + (" " + r["warn"] if r["warn"] else "")

    def on_fail(self, e):
        self.last = f"Не получилось: {e}" if e else "Остановлено."

    def on_end(self):
        self.th = None
        self.bar.hide()
        self.go.setText("Создать конспект")
        self.refresh()
        self.msg.setText(self.last)
        for k in ("pdf", "docx", "rep", "dir"):
            self.b[k].setEnabled(bool(self.res))

    def closeEvent(self, e):
        if self.th:
            self.work.flag.set()
            self.th.quit()
            self.th.wait(15000)
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(CSS)
    ico = paths.base() / "icon.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    w = Win()
    w.show()
    shot = os.environ.get("DLV_SHOT")          # снимок окна для проверки сборки
    if shot:
        from PySide6.QtCore import QTimer
        w.ph.add([x for x in sys.argv[1:] if x.lower().endswith(EXT)])
        QTimer.singleShot(1500, lambda: (w.grab().save(shot), app.quit()))
    sys.exit(app.exec())
