"""Per-user Windows setup. Never reads Chrome profiles or Codex credentials."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import winreg

SOURCE = Path(__file__).resolve().parent
DEST = Path(os.environ["LOCALAPPDATA"]) / "av1t0"
HOST = "org.av1t0.parser"
REG = r"Software\Google\Chrome\NativeMessagingHosts" + "\\" + HOST
MANIFEST = DEST / "native.json"


def install():
    codex = shutil.which("codex")
    if not codex:
        candidates = Path(os.environ["LOCALAPPDATA"]).glob("OpenAI/Codex/bin/*/codex.exe")
        codex = max(candidates, key=lambda p:p.stat().st_mtime, default=None)
    if not codex:
        raise SystemExit("Установите и откройте Codex, затем снова запустите install.bat.")
    DEST.mkdir(parents=True, exist_ok=True)
    m = json.loads((SOURCE/"extension/manifest.json").read_text(encoding="utf8"))
    digest = hashlib.sha256(base64.b64decode(m["key"])).hexdigest()[:32]
    ext_id = "".join(chr(97+int(v,16)) for v in digest)
    bridge = DEST / "bridge.py"
    host = DEST / "host.cmd"
    try:
        existing = winreg.QueryValue(winreg.HKEY_CURRENT_USER, REG)
        if existing and existing != str(MANIFEST):
            raise SystemExit("Имя локального канала уже занято.")
    except FileNotFoundError:
        pass
    if (SOURCE/"bridge.py") != bridge:
        shutil.copyfile(SOURCE/'ranking.py', DEST/'ranking.py')
        shutil.copyfile(SOURCE/'batches.py', DEST/'batches.py')
        shutil.copyfile(SOURCE/'price_store.py', DEST/'price_store.py')
        shutil.copyfile(SOURCE/"bridge.py", bridge)
        shutil.copytree(SOURCE/"extension", DEST/"extension", dirs_exist_ok=True)
    interpreter = sys.executable
    if (SOURCE/"runtime/python.exe").is_file() and Path(interpreter).resolve()==(SOURCE/"runtime/python.exe").resolve():
        if SOURCE != DEST:
            shutil.copytree(SOURCE/"runtime",DEST/"runtime",dirs_exist_ok=True)
        interpreter = str(DEST/"runtime/python.exe")
    host.write_text('@echo off\nchcp 65001 >nul\n"' + interpreter.replace("%","%%") +
                    '" -I -X utf8 "%~dp0bridge.py" --native\n', encoding="utf8")
    MANIFEST.write_text(json.dumps(dict(name=HOST, path=str(host), type="stdio",
        description="av1t0 local browser bridge", allowed_origins=[f"chrome-extension://{ext_id}/"])), encoding="utf8")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(MANIFEST))
    subprocess.run([str(codex),"mcp","add","av1t0","--",interpreter,"-I","-X","utf8",str(bridge)], check=True)
    print("Откройте chrome://extensions/ → Режим разработчика → Загрузить распакованное расширение.")
    print("В поле пути вставьте", DEST/"extension")
    print("Перезапустите Codex и откройте новый чат. Спросите «Проверь связь avito_status без поиска».")


if __name__ == "__main__":
    install()
