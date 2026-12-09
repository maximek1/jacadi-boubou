# Resize 4x5 — macOS GUI app

## Build

```bash
cd ~/path/to/macos-app
python3 -m venv venv
./venv/bin/pip install -U pillow numpy py2app PySide6
./venv/bin/python build.py py2app
./prune.sh                   # strips unused Qt modules, ~1.4 GB -> ~200 MB, re-signs
open "dist/Resize 4x5.app"
```

## Test

1. Window opens (first launch: right-click → Open if Gatekeeper complains).
2. "Choose folder…" → pick the bundled `input/` (10 images incl. 5 AVIF).
3. Grid shows 10 tiles: 3 green ✂ Crop (1120×1400), 7 blue ↑/↓/↕ Pad
   (1400×1750).
4. Process → `input_resized/` appears next to `input/` with 10 `.jpg` files.

## If launch fails

Run from Terminal to see the real error, send the output:

```bash
"dist/Resize 4x5.app/Contents/MacOS/Resize 4x5"
```

## Notes

- Output folder: `<picked-folder>_resized`, always cleared at start of run.
- Architecture = the Python that built it. python.org universal2 builds
  work on Intel + Apple Silicon.
- If AVIF tiles fail: `./venv/bin/pip install pillow-avif-plugin`, rebuild.
- Keep `resize_4_5.py` (engine) and `resize_4_5_gui.py` (GUI) in sync with
  the repo copies when changing code.
