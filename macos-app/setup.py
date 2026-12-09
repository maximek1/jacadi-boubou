"""py2app build for the GUI edition.

Build:  ./venv/bin/python setup.py py2app
Result: dist/Resize 4x5.app
"""
from pathlib import Path
from setuptools import setup

OPTIONS = {
    # resize_4_5 is imported by resize_4_5_gui and gets picked up automatically;
    # force the heavy deps into the bundle:
    "packages": ["PIL", "numpy", "PySide6"],
    # ensure stdlib C extensions make it into the bundle:
    "includes": ["math"],
    # No signing here: this py2app has no codesign_identity option.
    # prune.sh prunes unused Qt modules and signs manually afterwards.
}
if Path("app.icns").exists():
    OPTIONS["iconfile"] = "app.icns"

setup(
    name="Resize 4x5",
    app=["resize_4_5_gui.py"],
    options={"py2app": OPTIONS},
)
