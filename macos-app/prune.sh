#!/bin/bash
# Prune unused Qt modules from the py2app bundle, then re-sign.
# The app needs only QtCore, QtGui, QtWidgets (+shiboken).
set -e
APP="dist/Resize 4x5.app"
[ -d "$APP" ] || { echo "bundle not found"; exit 1; }

PYSIDE=$(ls -d "$APP"/Contents/Resources/lib/python*/PySide6 2>/dev/null | head -1)
[ -n "$PYSIDE" ] || { echo "PySide6 not found in bundle"; exit 1; }

echo "pruning $PYSIDE"

# 1. Drop every Qt framework except Core/Gui/Widgets
if [ -d "$PYSIDE/Qt/lib" ]; then
  ls -d "$PYSIDE/Qt/lib"/Qt*.framework | grep -Ev '/Qt(Core|Gui|Widgets)\.framework$' | xargs rm -rf
fi

# 2. Drop per-module bindings except the three we use + shiboken
ls "$PYSIDE"/*.so 2>/dev/null | grep -Ev '/(QtCore|QtGui|QtWidgets|shiboken)' | xargs rm -f 2>/dev/null || true

# 3. Drop plugins we don't use
PLUGINS="$PYSIDE/Qt/plugins"
if [ -d "$PLUGINS" ]; then
  rm -rf "$PLUGINS"/multimedia "$PLUGINS"/webengine* "$PLUGINS"/sensors \
         "$PLUGINS"/position "$PLUGINS"/qmltooling "$PLUGINS"/sceneprops \
         "$PLUGINS"/sqldrivers "$PLUGINS"/canbus "$PLUGINS"/networkinformation \
         "$PLUGINS"/multimediawidgets 2>/dev/null || true
fi

du -sh "$APP"

# 4. Clean re-sign (py2app's signatures are stale after pruning)
find "$APP" -depth -name "*.framework" -exec codesign --remove-signature {} \; 2>/dev/null || true
codesign --remove-signature "$APP" 2>/dev/null || true
codesign --force --deep -s - "$APP"

echo "done - launch with:"
echo 'open "dist/Resize 4x5.app"'
