"""Build a local Windows kit from an existing CPython installation. Offline only."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

SOURCE = Path(__file__).resolve().parent
FILES = ("bridge.py","setup.py","price_store.py","batches.py","ranking.py","install.bat","LICENSE","LOCAL.md","TEST_REPORT.md","verify_batch.py")
EXT = ("assistant.js","batch.js","calendar.js","extract.js","manifest.json","popup.css","popup.html","popup.js")


def assemble(target):
    runtime=target/"runtime"
    runtime.mkdir(parents=True)
    (target/"extension").mkdir()
    home=Path(sys.base_prefix)
    version=f"python{sys.version_info.major}{sys.version_info.minor}"
    for name in ("python.exe","python3.dll",version+".dll","LICENSE.txt","vcruntime140.dll","vcruntime140_1.dll"):
        shutil.copyfile(home/name,runtime/name)
    for name in ("_bz2.pyd","_decimal.pyd","_hashlib.pyd","_lzma.pyd","_queue.pyd","_socket.pyd",
                 "_sqlite3.pyd","libcrypto-3.dll","select.pyd","sqlite3.dll","unicodedata.pyd"):
        shutil.copyfile(home/"DLLs"/name,runtime/name)
    (runtime/(version+"._pth")).write_text(version+".zip\n.\n",encoding="ascii")
    lib=home/"Lib"
    with zipfile.ZipFile(runtime/(version+".zip"),"w",zipfile.ZIP_DEFLATED) as z:
        for name in sorted(sys.stdlib_module_names):
            if (lib/(name+".py")).is_file():
                z.write(lib/(name+".py"),name+".py")
            if name in {"encodings","collections","concurrent","email","html","importlib","json",
                        "logging","pathlib","re","sqlite3","tomllib","urllib","xml","zipfile"}:
                for file in (lib/name).rglob("*.py"):
                    z.write(file,file.relative_to(lib))
    for file in FILES:
        shutil.copyfile(SOURCE/file,target/file)
    for file in EXT:
        shutil.copyfile(SOURCE/"extension"/file,target/"extension"/file)
    check=[runtime/"python.exe","-I","-B","-X","utf8"]
    env=dict(os.environ,PATH=str(runtime)+";"+os.environ["SystemRoot"]+r"\System32")
    subprocess.run([*check,"-c","import winreg, sqlite3, hashlib, subprocess, shutil; "
                    "sqlite3.connect(':memory:').execute('SELECT 1'); hashlib.sha256(b'x')"],check=True,cwd=target,env=env)
    data=subprocess.check_output([*check,target/"bridge.py"],input=b'{"id":1,"method":"tools/list"}\n',cwd=target,env=env)
    if b"avito_links" not in data:
        raise RuntimeError("Missing tools")


if __name__=="__main__":
    out=SOURCE/"dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        target=Path(temp)/"av1t0"
        assemble(target)
        print(shutil.make_archive(str(out/"av1t0-local-win"),"zip",temp,"av1t0"))
