#!/bin/bash
# Prune unused modules from the py2app bundle, then sign every Mach-O.
# codesign --deep is NOT sufficient: it skips loose .so/.dylib files,
# which macOS then kills at import time (Code Signature Invalid).
set -e
APP="dist/Resize 4x5.app"
[ -d "$APP" ] || { echo "bundle not found"; exit 1; }

echo "== pruning =="
PYSIDE=$(ls -d "$APP"/Contents/Resources/lib/python*/PySide6 2>/dev/null | head -1)
if [ -n "$PYSIDE" ]; then
  # Qt frameworks: keep only Core/Gui/Widgets (+DBus, a hard QtGui dep on macOS)
  find "$PYSIDE" -depth -name "Qt*.framework" |
    grep -Ev '/Qt(Core|Gui|Widgets|DBus)\.framework$' |
    while read -r fw; do rm -rf "$fw"; done
  # per-module bindings: keep only the three used + shiboken
  find "$PYSIDE" -maxdepth 1 -name "*.so" |
    grep -Ev '/(QtCore|QtGui|QtWidgets|shiboken)' |
    while read -r so; do rm -f "$so"; done
  # plugin dirs the app never loads
  find "$PYSIDE" -depth -type d \( \
      -name multimedia -o -name "webengine*" -o -name sensors \
      -o -name position -o -name qmltooling -o -name sceneprops \
      -o -name sqldrivers -o -name canbus -o -name networkinformation \
      -o -name multimediawidgets -o -name translations -o -name qml \) \
      -exec rm -rf {} + 2>/dev/null || true
fi

LIBS=$(ls -d "$APP"/Contents/Resources/lib/python* 2>/dev/null | head -1)
if [ -n "$LIBS" ]; then
  # numpy test suite, typing stubs, docs; PIL docs; setuptools remnants
  rm -rf "$LIBS"/numpy/tests "$LIBS"/numpy/_core/tests "$LIBS"/numpy/f2py \
         "$LIBS"/numpy/typing "$LIBS"/numpy/doc "$LIBS"/numpy/source \
         "$LIBS"/numpy/lib/tests "$LIBS"/numpy/ma/tests \
         "$LIBS"/numpy/linalg/tests "$LIBS"/numpy/random/tests \
         "$LIBS"/numpy/fft/tests "$LIBS"/numpy/polynomial/tests \
         "$LIBS"/numpy/distutils "$LIBS"/numpy/testing \
         "$LIBS"/numpy/__pycache__ 2>/dev/null || true
  find "$LIBS"/PIL -depth -type d \( -name test -o -name tests -o -name docs \) \
       -exec rm -rf {} + 2>/dev/null || true
  rm -rf "$LIBS"/setuptools "$LIBS"/pkg_resources "$LIBS"/_distutils_hack \
         "$LIBS"/pip 2>/dev/null || true
fi

# stray Tcl/Tk that py2app copies when tkinter is detectable
rm -rf "$APP"/Contents/Frameworks/Tcl.framework \
       "$APP"/Contents/Frameworks/Tk.framework 2>/dev/null || true

echo "== completing stdlib C extensions (py2app misses new-Python modules) =="
SRC_DYNLOAD=$(python3 -c 'import sysconfig; print(sysconfig.get_config_var("DESTSHARED"))' 2>/dev/null || true)
DST_DYNLOAD=$(ls -d "$APP"/Contents/Resources/lib/python*/lib-dynload 2>/dev/null | head -1)
if [ -n "$SRC_DYNLOAD" ] && [ -d "$SRC_DYNLOAD" ] && [ -n "$DST_DYNLOAD" ]; then
  for f in "$SRC_DYNLOAD"/*.so; do
    b=$(basename "$f")
    [ -e "$DST_DYNLOAD/$b" ] || { cp "$f" "$DST_DYNLOAD/$b"; echo "added $b"; }
  done
else
  echo "  skipped (src=$SRC_DYNLOAD dst=$DST_DYNLOAD)"
fi

echo "== size after pruning =="
du -sh "$APP"
du -sm "$APP"/Contents/Resources/lib/python*/[A-Za-z]* 2>/dev/null | sort -rn | head -12

echo "== signing (every Mach-O, then frameworks, then the app) =="
# any Mach-O file, whatever its name: .so/.dylib but also Contents/MacOS/*
find "$APP" -type f -print0 |
  while IFS= read -r -d '' f; do
    case "$f" in *.framework/*) continue ;; esac
    if file "$f" | grep -q Mach-O; then
      codesign --force -s - "$f" || echo "FAILED: $f"
    fi
  done
find "$APP" -depth -name "*.framework" -print0 |
  while IFS= read -r -d '' fw; do
    if codesign --force -s - "$fw" 2>/dev/null; then continue; fi
    # stale Info.plist seal -> strip and sign the inner Mach-O directly
    codesign --remove-signature "$fw" 2>/dev/null || true
    find "$fw" -type f -print0 |
      while IFS= read -r -d '' f; do
        if file "$f" | grep -q Mach-O; then
          codesign --force -s - "$f" || echo "FAILED: $f"
        fi
      done
  done
codesign --force -s - "$APP" || echo "FAILED: app"

codesign --verify "$APP" && echo "signature ok"
echo "== done =="
echo 'launch with:  open "dist/Resize 4x5.app"'
