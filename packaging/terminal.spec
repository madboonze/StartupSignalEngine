# PyInstaller recipe. Build with scripts/build_app.sh (on the OS you are targeting).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).parent
package = root / "src" / "startup_signal"
datas = [
    (str(root / "web" / "dist"), "startup_signal/web"),
    (str(package / "migrations"), "startup_signal/migrations"),
]
binaries = []
hidden = ["sqlalchemy.dialects.sqlite", "sqlalchemy.dialects.postgresql", "logging.config"]
for name in ("startup_signal", "uvicorn", "alembic"):
    hidden += collect_submodules(name)
for name in ("webview", "psycopg", "psycopg_binary"):
    d, b, h = collect_all(name)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h

a = Analysis([str(root / "packaging" / "launcher.py")], pathex=[str(root / "src")],
             datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="StartupSignalTerminal", console=False)
bundle = COLLECT(exe, a.binaries, a.datas, name="StartupSignalTerminal")
if sys.platform == "darwin":
    app = BUNDLE(bundle, name="Startup Signal Terminal.app",
                 bundle_identifier="local.startupsignal.terminal",
                 info_plist={"CFBundleShortVersionString": "0.4.0", "NSHighResolutionCapable": True})
