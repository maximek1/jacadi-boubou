"""Resize 4x5 — GUI edition.

Reuses the engine from resize_4_5.py and adds a Qt window:
  choose a folder (native dialog, starts in Home) -> thumbnail preview with
  per-file classification, loaded on a background thread -> Process button.

Usage:
  python resize_4_5_gui.py            # window
  python resize_4_5_gui.py <folder>   # process directly, no window

Bundled as Resize4x5.exe (windowed build: launching it opens the window).
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from resize_4_5 import TOUCH, classify, classify_image, process, process_folder, clear_dir

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
THUMB = 160

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QPalette, QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

BADGES = {"crop": "✂", "pad-up": "↑", "pad-down": "↓",
          "pad-both": "↕", "empty": "✕"}


def scan_folder(src: Path):
    return sorted(p for p in src.rglob("*") if p.suffix.lower() in EXTS)


def classify_file(path: Path, threshold: int, touch: int):
    """Return (mode, info) for one file; info shows the real target size."""
    img = Image.open(path).convert("RGB")
    mode, _ = classify_image(img, threshold, touch)
    w, h = img.size
    tw, th = (round(h * 4 / 5), h) if mode == "crop" else (w, round(w * 5 / 4))
    return mode, f"{mode} -> {tw}x{th}"


class Loader(QThread):
    """Scan+classify+thumbnail off the UI thread; emits tiles as ready."""
    loaded = Signal(object, object, object, object, object)
    done = Signal()

    def __init__(self, files, threshold, touch):
        super().__init__()
        self.files = files
        self.threshold = threshold
        self.touch = touch

    def run(self):
        for p in self.files:
            if self.isInterruptionRequested():
                return
            try:
                mode, info = classify_file(p, self.threshold, self.touch)
                img = Image.open(p).convert("RGB")
                thumb = img.copy()
                thumb.thumbnail((THUMB, THUMB))
                raw = thumb.tobytes("raw", "RGB")
                self.loaded.emit(p, mode, info,
                                 (raw, thumb.width, thumb.height),
                                 f"{img.width}×{img.height}")
            except Exception:
                self.loaded.emit(p, "empty", "unreadable", None, "")
            self.done.emit()


class Item(QFrame):
    AMBER = "#ffc53d"

    def __init__(self, path: Path, auto_mode: str, info: str, thumb, dims: str):
        super().__init__()
        self.path = path
        self.auto_mode = auto_mode
        self.override: str | None = None
        self.selected = False
        self.info = info
        self.bad = auto_mode == "empty"
        raw, tw, th = thumb

        qimg = QImage(raw, tw, th, tw * 3, QImage.Format_RGB888)
        self.orig_pixmap = QPixmap.fromImage(qimg)
        self.pic = QLabel()
        self.pic.setPixmap(self.orig_pixmap)
        self.pic.setFixedSize(THUMB + 8, THUMB + 8)
        self.pic.setStyleSheet("border:none; background:transparent;")

        self.badge = None  # mode shown in the verdict line instead
        dark = self.palette().color(QPalette.Window).lightness() < 128
        self.dark = dark
        self.muted = "#aaaaaa" if dark else "#555555"
        self.name_label = QLabel(
            path.name if len(path.name) <= 28
            else path.stem[:24] + "…" + path.suffix)
        self.name_label.setAlignment(Qt.AlignHCenter)
        self.dims_text = dims
        self.dims_label = QLabel(dims)
        self.dims_label.setAlignment(Qt.AlignHCenter)
        self.dims_label.setStyleSheet(f"color:{self.muted};")
        self.verdict = QLabel()
        self.verdict.setAlignment(Qt.AlignHCenter)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 8)
        lay.setSpacing(3)
        lay.addWidget(self.pic, 0, Qt.AlignHCenter)
        lay.addWidget(self.name_label, 0, Qt.AlignHCenter)
        lay.addWidget(self.dims_label, 0, Qt.AlignHCenter)
        lay.addWidget(self.verdict, 0, Qt.AlignHCenter)
        self.setObjectName("tile")
        self.restyle()
        self.setFixedSize(THUMB + 20, THUMB + 96)

    @property
    def mode(self) -> str:
        return self.override or self.auto_mode

    def set_selected(self, on: bool):
        self.selected = on
        self.restyle()

    def apply_override(self, mode: str | None):
        self.override = mode if mode != self.auto_mode else None
        if self.override:
            # preview the actual result of the forced mode
            img = Image.open(self.path).convert("RGB")
            _, bbox = classify_image(img, 235, TOUCH)
            result, _ = process(img, self.override, bbox, 235)
            thumb = result.copy()
            thumb.thumbnail((THUMB, THUMB))
            raw = thumb.tobytes("raw", "RGB")
            qimg = QImage(raw, thumb.width, thumb.height,
                          thumb.width * 3, QImage.Format_RGB888)
            self.pic.setPixmap(QPixmap.fromImage(qimg))
        else:
            self.pic.setPixmap(self.orig_pixmap)
        self.restyle()

    def restyle(self):
        dark, bad = self.dark, self.bad
        if bad:
            color = "#ff5a5a" if dark else "#b00020"
        elif self.mode == "crop":
            color = "#4cd47c" if dark else "#0a7d32"
        else:
            color = "#6ca6ff" if dark else "#1a56b0"
        if self.override:
            color = self.AMBER

        if bad:
            base, target = "Skipped", None
        else:
            base = {"crop": "Crop", "pad-up": "Pad-up",
                    "pad-down": "Pad-down", "pad-both": "Pad-both"}[self.mode]
            dw, dh = (int(v) for v in self.dims_text.split("×"))
            target = (f"{round(dh * 4 / 5)}×{dh}" if self.mode == "crop"
                      else f"{dw}×{round(dw * 5 / 4)}")
        self.verdict.setText(base + (" (manual)" if self.override else ""))
        self.verdict.setStyleSheet(f"color:{color}; font-weight:bold;")
        if target:
            self.dims_label.setText(f"{self.dims_text} → {target}")

        border = "#b00020" if bad else "#555555" if dark else "#dddddd"
        bg = "#2e2e2e" if dark else "#fafafa"
        if self.selected:
            border = "#4d9dff" if dark else "#0a84ff"
            bg = "#1c2e44" if dark else "#eef4fb"
        elif self.override:
            border = self.AMBER
        self.setStyleSheet(
            f"#tile {{ background:{bg};"
            f"border:{2 if self.selected else 1}px solid {border};"
            f"border-radius:8px; }}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ControlModifier:
            self.window().toggle_select(self)
            event.accept()
        else:
            super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        self.window().tile_menu(self, event.globalPos())


class Worker(QThread):
    progress = Signal(int)
    done = Signal(int)

    def __init__(self, items, out: Path, threshold, touch):
        super().__init__()
        self.items = items
        self.out = out
        self.threshold = threshold
        self.touch = touch

    def run(self):
        clear_dir(self.out, False)
        failures = 0
        for i, item in enumerate(self.items):
            try:
                img = Image.open(item.path).convert("RGB")
                mode, bbox = classify_image(img, self.threshold, self.touch)
                effective = item.override or mode
                if effective != "empty":
                    result, _ = process(img, effective, bbox, self.threshold)
                    dest = (self.out / item.path.stem).with_suffix(".jpg")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    result.save(dest, quality=95, subsampling=0)
                else:
                    failures += 1
            except Exception:
                failures += 1
            self.progress.emit(i + 1)
        self.done.emit(failures)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Resize 4x5")
        self.resize(860, 620)
        self.items: list[Item] = []
        self.selected: set[Item] = set()
        self.out: Path | None = None
        self._cols = 0
        self.loader: Loader | None = None

        self.pick = QPushButton("Choose folder…")
        self.pick.clicked.connect(self.choose)
        self.folder = QLabel("No folder selected")
        self.process_btn = QPushButton("Process")
        self.process_btn.setEnabled(False)
        self.process_btn.clicked.connect(self.start)
        self.bar = QProgressBar()
        self.bar.setVisible(False)

        top = QHBoxLayout()
        top.addWidget(self.pick)
        top.addWidget(self.folder, 1)
        top.addWidget(self.process_btn)

        self.grid_host = QScrollArea()
        self.grid_host.setWidgetResizable(True)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.grid_host.setWidget(inner)

        lay = QVBoxLayout()
        lay.addLayout(top)
        lay.addWidget(self.grid_host)
        lay.addWidget(self.bar)
        central = QWidget()
        central.setLayout(lay)
        self.setCentralWidget(central)

    def choose(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the folder of images to resize", str(Path.home()))
        if not folder:
            return
        src = Path(folder)
        files = scan_folder(src)
        self.out = src.parent / (src.name + "_resized")
        self.folder.setText(f"{src}  ({len(files)} images)")

        if self.loader and self.loader.isRunning():
            self.loader.requestInterruption()
            self.loader.wait()

        while self.grid.count():
            child = self.grid.takeAt(0)
            if w := child.widget():
                w.deleteLater()
        self.items = []
        self.selected.clear()
        self._cols = 0
        self.bar.setVisible(True)
        self.bar.setRange(0, len(files))
        self.bar.setValue(0)
        self.pick.setEnabled(False)
        self.process_btn.setEnabled(False)

        self.loader = Loader(files, 235, TOUCH)
        self.loader.loaded.connect(self.add_item)
        self.loader.done.connect(self.loaded_all)
        self.loader.start()

    def toggle_select(self, item: Item):
        item.set_selected(item not in self.selected)
        if item.selected:
            self.selected.add(item)
        else:
            self.selected.discard(item)

    def tile_menu(self, item: Item, pos):
        targets = (self.selected if item in self.selected
                   and self.selected else {item})
        if all(it.bad for it in targets):
            return
        menu = QMenu(self)
        acts = [
            ("Back to auto", None),
            ("Force crop", "crop"),
            ("Force pad ↑", "pad-up"),
            ("Force pad ↓", "pad-down"),
            ("Force pad ↕", "pad-both"),
        ]
        for label, mode in acts:
            act = menu.addAction(label)
            if len(targets) > 1:
                act.setText(f"{label}  ({len(targets)} tiles)")
            act.triggered.connect(
                lambda _, m=mode: self.apply_override(targets, m))
        menu.exec(pos)

    def apply_override(self, targets: set, mode: str | None):
        for it in targets:
            it.apply_override(mode)
        self.process_btn.setEnabled(bool(self.items) and
                                    not all(it.bad for it in self.items))

    def _current_cols(self):
        return max(1, self.grid_host.viewport().width() // (THUMB + 32))

    def add_item(self, path, mode, info, thumb, dims):
        it = Item(path, mode, info, thumb, dims)
        self.items.append(it)
        self._cols = self._current_cols()
        i = len(self.items) - 1
        self.grid.addWidget(it, i // self._cols, i % self._cols,
                            Qt.AlignLeft | Qt.AlignTop)
        self.bar.setValue(len(self.items))

    def loaded_all(self):
        self.bar.setVisible(False)
        self.pick.setEnabled(True)
        self.process_btn.setEnabled(bool(self.items) and
                                    not all(it.bad for it in self.items))

    def _reflow(self, force=False):
        if not self.items:
            return
        cols = self._current_cols()
        if not force and cols == self._cols:
            return
        self._cols = cols
        for i, it in enumerate(self.items):
            self.grid.addWidget(it, i // cols, i % cols,
                                Qt.AlignLeft | Qt.AlignTop)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def start(self):
        self.bar.setVisible(True)
        self.bar.setRange(0, len(self.items))
        self.process_btn.setEnabled(False)
        self.pick.setEnabled(False)
        self.worker = Worker(self.items, self.out, 235, TOUCH)
        self.worker.progress.connect(self.bar.setValue)
        self.worker.done.connect(self.finished)
        self.worker.start()

    def finished(self, failures):
        self.bar.setVisible(False)
        self.process_btn.setEnabled(True)
        self.pick.setEnabled(True)
        tail = (f"Done.\n{len(self.items) - failures}/{len(self.items)} "
                f"files written to\n{self.out}"
                if not failures else
                f"Finished with {failures} failure(s).\nOutput: {self.out}")
        QMessageBox.information(self, "Resize 4x5", tail)


def run_gui():
    app = QApplication(sys.argv)
    win = Window()
    win.show()
    sys.exit(app.exec())


def main():
    ap = argparse.ArgumentParser(
        description="Resize 4x5, GUI edition: pick a folder of images, "
                    "preview, process into a sibling '<name>_resized' folder.")
    ap.add_argument("folders", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--threshold", type=int, default=235)
    ap.add_argument("--touch", type=int, default=TOUCH)
    args = ap.parse_args()

    if args.folders:
        failures = 0
        for f in args.folders:
            src = Path(f)
            failures += process_folder(
                src, src.parent / (src.name + "_resized"), args)
        sys.exit(1 if failures else 0)

    run_gui()


if __name__ == "__main__":
    main()
