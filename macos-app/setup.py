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
    # After building, PRUNE unused Qt modules (the app uses only
    # QtCore/QtGui/QtWidgets) BEFORE signing:
    #   APP="dist/Resize 4x5.app"
    #   find "$APP" -depth -name "*.framework" -exec codesign --remove-signature {} \; 2>/dev/null
    #   rm -rf "$APP"/Contents/Resources/lib/python*/PySide6/Qt{WebEngine,Quick,QuickWidgets,QuickControls2,Qml,QmlModels,QmlCompiler,WebChannel,WebSockets,Network,NetworkAuth,Multimedia,MultimediaWidgets,Pdf,PdfWidgets,Positioning,Location,3D*,Charts,DataVisualization,Designer,Help,PrintSupport,RemoteObjects,Sensors,SerialPort,Sql,StateMachine,Svg,Test,TextToSpeech,Uix,VirtualKeyboard,Web}* 2>/dev/null
    #   codesign --force --deep -s - "$APP"
    # py2app's built-in codesign chokes on PySide6 frameworks; sign manually:
    #   codesign --deep -s - "dist/Resize 4x5.app"
    "codesign_identity": None,
}
if Path("app.icns").exists():
    OPTIONS["iconfile"] = "app.icns"

setup(
    name="Resize 4x5",
    app=["resize_4_5_gui.py"],
    options={"py2app": OPTIONS},
)
