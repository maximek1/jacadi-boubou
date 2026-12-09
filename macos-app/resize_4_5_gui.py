"""Resize 4x5 — GUI edition.

Reuses the engine from resize_4_5.py and adds a Qt window:
  choose a folder (native Explorer dialog, starts in Home) -> thumbnail
  preview with per-file classification -> Process button -> summary.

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

from resize_4_5 import TOUCH, classify, process

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
THUMB = 160


def scan_folder(src: Path):
    return sorted(p for p in src.rglob("*") if p.suffix.lower() in EXTS)


def classify_file(path: Path, threshold: int, touch: int):
    """Return (mode, info) for one file; info describes the target size."""
    img = Image.open(path).convert("RGB")
    gray = np.asarray(img.convert("L")).astype(np.int16)
    mode, _ = classify(gray < threshold, touch)
    info = ("crop -> 1120x1400" if mode == "crop" else "pad -> 1400x1750")
    return mode, info

def run_gui():
    from PySide6.QtCore import QThread, Qt, Signal
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame,
                                   QGridLayout, QHBoxLayout, QLabel,
                                   QMainWindow, QMessageBox, QProgressBar,
                                   QPushButton, QScrollArea, QVBoxLayout,
                                   QWidget)

    BADGES = {"crop": "✂", "pad-up": "↑", "pad-down": "↓",
              "pad-both": "↕", "empty": "✕"}

    class Item(QFrame):
        def __init__(self, path: Path, threshold: int, touch: int):
            super().__init__()
            self.path = path
            img = Image.open(path).convert("RGB")
            self.mode, self.info = classify_file(path, threshold, touch)
            self.bad = self.mode == "empty"
            w, h = img.size

            thumb = img.copy()
            thumb.thumbnail((THUMB, THUMB))
            data = thumb.tobytes("raw", "RGB")
            qimg = QImage(data, thumb.width, thumb.height,
                          thumb.width * 3, QImage.Format_RGB888)
            pic = QLabel()
            pic.setPixmap(QPixmap.fromImage(qimg))
            pic.setFixedSize(THUMB + 8, THUMB + 8)
            pic.setStyleSheet("border:none; background:transparent;")

            badge = QLabel(BADGES.get(self.mode, "?"))
            badge.setParent(pic)
            badge.setFixedSize(26, 26)
            badge.setAlignment(Qt.AlignCenter)

            from PySide6.QtGui import QPalette
            dark = self.palette().color(QPalette.Window).lightness() < 128
            muted = "#aaaaaa" if dark else "#555555"
            card_bg = "#2e2e2e" if dark else "#fafafa"
            card_border = "#b00020" if self.bad else ("#555555" if dark else "#dddddd")
            hover_bg = "#3a4a5f" if dark else "#eef4fb"
            hover_border = "#4d9dff" if dark else "#0a84ff"

            if self.bad:
                color = "#ff5a5a" if dark else "#b00020"
            elif self.mode == "crop":
                color = "#4cd47c" if dark else "#0a7d32"
            else:
                color = "#6ca6ff" if dark else "#1a56b0"
            badge.setStyleSheet(
                f"background:rgba(128,128,128,0.25); border-radius:13px;"
                f"color:{color}; font-size:15px; font-weight:bold;")
            badge.move(THUMB + 8 - 32, 6)

            name = QLabel(path.name if len(path.name) <= 28
                          else path.stem[:24] + "…" + path.suffix)
            name.setAlignment(Qt.AlignHCenter)
            dims = QLabel(f"{w}×{h} → {self.info.split('->')[1].strip()}")
            dims.setAlignment(Qt.AlignHCenter)
            dims.setStyleSheet(f"color:{muted};")
            verdict = QLabel("Skipped" if self.bad else
                             self.info.split("->")[0].strip().capitalize())
            verdict.setAlignment(Qt.AlignHCenter)
            verdict.setStyleSheet(f"color:{color}; font-weight:bold;")

            lay = QVBoxLayout(self)
            lay.setContentsMargins(6, 6, 6, 8)
            lay.setSpacing(3)
            lay.addWidget(pic, 0, Qt.AlignHCenter)
            lay.addWidget(name, 0, Qt.AlignHCenter)
            lay.addWidget(dims, 0, Qt.AlignHCenter)
            lay.addWidget(verdict, 0, Qt.AlignHCenter)
            border = card_border
            self.setObjectName("tile")
            self.setStyleSheet(
                f"#tile {{ background:{card_bg}; border:1px solid {border};"
                f"border-radius:8px; }}"
                f"#tile:hover {{ background:{hover_bg};"
                f"border-color:{hover_border}; }}")
            self.setFixedSize(THUMB + 20, THUMB + 96)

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
            from resize_4_5 import clear_dir
            clear_dir(self.out, False)
            failures = 0
            for i, item in enumerate(self.items):
                try:
                    img = Image.open(item.path).convert("RGB")
                    gray = np.asarray(img.convert("L")).astype(np.int16)
                    mask = gray < self.threshold
                    mode, bbox = classify(mask, self.touch)
                    if mode != "empty":
                        result, _ = process(img, mode, bbox, self.threshold)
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
            self.out: Path | None = None
            self._cols = 0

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
                self, "Choose the folder of images to resize",
                str(Path.home()))
            if not folder:
                return
            src = Path(folder)
            files = scan_folder(src)
            self.out = src.parent / (src.name + "_resized")
            self.folder.setText(f"{src}  ({len(files)} images)")

            while self.grid.count():
                child = self.grid.takeAt(0)
                if w := child.widget():
                    w.deleteLater()
            self.items = []
            for p in files:
                self.items.append(Item(p, 235, TOUCH))
            self._reflow(force=True)
            self.process_btn.setEnabled(bool(files) and
                                        not all(it.bad for it in self.items))

        def _reflow(self, force=False):
            if not self.items:
                return
            cols = max(1, self.grid_host.viewport().width() // (THUMB + 24))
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
        from resize_4_5 import process_folder
        failures = 0
        for f in args.folders:
            src = Path(f)
            failures += process_folder(
                src, src.parent / (src.name + "_resized"), args)
        sys.exit(1 if failures else 0)

    run_gui()


if __name__ == "__main__":
    main()
