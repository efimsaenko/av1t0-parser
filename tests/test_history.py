import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import bridge
import batches
import price_store


def page(day, *prices):
    return {"observed": f"2030-01-{day:02d}T12:00:00Z", "pages": day,
            "rows": [dict(id="65",title="Лампа",price=p,url="https://www.avito.ru/moskva/dom/lamp_65?ref=1")
                     for p in prices]}


def test_changes(tmp_path):
    path = tmp_path/"prices.sqlite3"
    for day, amounts in enumerate([(1200,"1 100 ₽"),("1100",),("от 300 ₽",),(900,),("1 100 руб.",)],1):
        price_store.record(path,"Дом",page(day,*amounts))
    price_store.record(path,"Дом",page(2,1))
    price_store.record(path,"work",page(1,10))
    rows = price_store.read(path,"дом")["rows"]
    assert len(rows)==1 and rows[0]["last_price"]==1100 and rows[0]["last_delta"]==200
    assert rows[0]["url"].endswith("_65")
    events = price_store.read(path,"Дом","65")["rows"]
    assert [r["delta"] for r in events]==[200,-200,None]
    assert price_store.read(path,"work")["rows"][0]["last_price"]==10
    assert not price_store.read(path,"empty")["rows"]


def test_missing_price_and_demo(tmp_path):
    path = tmp_path/"prices.sqlite3"
    price_store.record(path,"a",page(1,None))
    assert not price_store.read(path,"a","65")["rows"]
    price_store.record(path,"a",page(2,500))
    data = page(3,120)
    data["rows"][0]["currency"]="USD"
    price_store.record(path,"a",data)
    demo=page(4,100)
    demo["rows"][0]["source"]="demo"
    price_store.record(path,"a",demo)
    saved=price_store.read(path,"a")["rows"][0]
    assert saved["last_price"]==500 and saved["last_seen"].startswith("2030-01-03")
    assert saved["price_seen"].startswith("2030-01-02")


def test_empty_corrupt(tmp_path):
    path=tmp_path/"prices.sqlite3"
    path.touch()
    assert not price_store.read(path,"a")["rows"]
    price_store.record(path,"a",page(1,300))
    assert price_store.read(path,"a")["rows"]
    path.write_bytes(b"not sqlite")
    with pytest.raises(ValueError):
        price_store.read(path,"a")
    with pytest.raises(ValueError):
        price_store.record(path,"a",page(2,100))
    assert path.read_bytes()==b"not sqlite"


def test_partial_results(tmp_path):
    root=tmp_path/"queue"
    job=dict(token="a"*32,profile="home")
    (tmp_path/"prices.sqlite3").write_bytes(b"broken")
    batches.save(root,job,page(1,40))
    assert batches.fetch(root,"home",job["token"])["running"]
    batches.save(root,job,final=dict(error="ACCESS_STOP",complete=False))
    result=batches.fetch(root,"home",job["token"])
    assert result["total"]==1 and result["history_warning"] and not result["running"]
    with pytest.raises(ValueError):
        batches.fetch(root,"office",job["token"])


def test_restart_isolated_python(tmp_path):
    for f in ["bridge.py","price_store.py","batches.py","ranking.py"]:
        shutil.copyfile(Path(bridge.__file__).with_name(f),tmp_path/f)
    price_store.record(tmp_path/"prices.sqlite3","default",page(1,100))
    req={"id":1,"method":"tools/call","params":{"name":"avito_history","arguments":{}}}
    for _ in range(2):
        data=subprocess.check_output([sys.executable,"-I",str(tmp_path/"bridge.py")],
                                    input=json.dumps(req).encode()+b"\n")
        assert json.loads(json.loads(data)["result"]["content"][0]["text"])["rows"][0]["last_price"]==100


@pytest.mark.parametrize("arg",[{"profile":"../a"},{"profile":"."},{"profile":"a/b"}])
def test_bad_profiles(arg):
    with pytest.raises(ValueError):
        bridge.call("avito_history",arg)


def test_many_items(tmp_path):
    root=tmp_path/"queue"
    job=dict(token="b"*32,profile="all")
    for day in range(1,11):
        data=page(day,*([500]*100))
        for index,row in enumerate(data["rows"]):
            row["id"]=str(index+100*day)
        batches.save(root,job,data)
    batches.save(root,job,final=dict(complete=True))
    data=batches.fetch(root,"all",job["token"],offset=990,limit=15)
    assert data["total"]==1000 and len(data["rows"])==10 and "next_offset" not in data


def test_price_notifications(tmp_path):
    root=tmp_path/"queue"
    old=dict(token="a"*32,profile="home")
    current=dict(token="b"*32,profile="home")
    batches.save(root,old,page(1,500))
    batches.save(root,current,page(2,450))
    batches.save(root,current,page(3,450))
    report=batches.fetch(root,"home",current["token"])
    assert report["changes"]==1 and report["total"]==1
    assert report["price_drops"]==[dict(id="65",price=450,previous=500,delta=-50)]
    batches.save(root,current,page(4,600))
    assert not batches.fetch(root,"home",current["token"])["price_drops"]
