import json
from pathlib import Path
import subprocess
import sys

import pytest

import bridge


@pytest.mark.parametrize("urls", [[],["http://example.org"],["https://www.avito.ru.evil.org/a"],
                                  ["https://www.avito.ru/a#secret"],["file:///private"]])
def test_reject_links(urls):
    with pytest.raises(ValueError):
        bridge.validate("avito_links",{"urls":urls})


def test_launch_blank_only(monkeypatch,tmp_path):
    exe=tmp_path/"Google/Chrome/Application/chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    monkeypatch.setenv("PROGRAMFILES",str(tmp_path))
    commands=[]
    monkeypatch.setattr(bridge.subprocess,"Popen",lambda cmd,**kw: commands.append(cmd))
    bridge.launch_blank()
    assert commands==[[str(exe),"about:blank"]]


@pytest.mark.skipif(sys.platform!="win32",reason="Windows installer")
def test_kit(tmp_path):
    import pack_windows
    kit=tmp_path/"Набор для ПК"
    pack_windows.assemble(kit)
    destination=tmp_path/"Пробная установка"
    # Run the real copy logic without touching the registry or Codex configuration.
    code="""
import sys,runpy,types,subprocess
from pathlib import Path
from contextlib import nullcontext
state=runpy.run_path('setup.py')['install'].__globals__
dest=Path(sys.argv[1])
state.update(DEST=dest,MANIFEST=dest/'native.json',
             winreg=types.SimpleNamespace(HKEY_CURRENT_USER=0,REG_SZ=1,QueryValue=lambda *a:None,
                 CreateKey=lambda *a:nullcontext(),SetValueEx=lambda *a:None))
state['shutil'].which=lambda _: 'stub.exe'
commands=[]
subprocess.run=lambda args,**kw: commands.append(args)
state['install']()
assert commands[0][5]==str(dest/'runtime/python.exe')
"""
    subprocess.run([kit/"runtime/python.exe","-I","-X","utf8","-c",code,destination],cwd=kit,check=True)
    request={"id":1,"method":"tools/call","params":{"name":"avito_history","arguments":{}}}
    out=subprocess.check_output([destination/"runtime/python.exe","-I","-X","utf8",destination/"bridge.py"],
                                input=json.dumps(request).encode()+b"\n",cwd=destination)
    assert json.loads(json.loads(out)["result"]["content"][0]["text"])["rows"]==[]
    assert (destination/"extension/batch.js").is_file()
    assert json.loads((destination/"native.json").read_text())["path"]==str(destination/"host.cmd")
