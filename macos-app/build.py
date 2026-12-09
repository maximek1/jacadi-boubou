"""Build wrapper: disable py2app's built-in ad-hoc signing.

Some py2app versions call codesign unconditionally at the end of the
build and die on PySide6's nested frameworks ("Cannot sign bundle").
prune.sh prunes and signs manually afterwards, so signing here is
skipped entirely.

Usage:  python build.py py2app
"""
import py2app.build_app
import py2app.util
import runpy

py2app.util.codesign_adhoc = lambda *a, **k: None
py2app.build_app.codesign_adhoc = lambda *a, **k: None

runpy.run_path("setup.py", run_name="__main__")
