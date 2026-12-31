import json
from pathlib import Path
import subprocess
import sys

import pytest
import bridge


def test_protocol():
    requests = [
        {"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 1, "method": "tools/list"},
        {"id": 2, "method": "tools/call", "params": {"name": "avito_book", "arguments": {}}},
    ]
    reply = subprocess.check_output([sys.executable, "-I", str(Path(bridge.__file__))],
                                    input=b"".join(json.dumps(r).encode()+b"\n" for r in requests))
    init, listing, error = [json.loads(row)["result"] for row in reply.splitlines()]
    assert init["serverInfo"]["version"] == "4.1.2"
    assert {t["name"] for t in listing["tools"]} == {"avito_review","avito_details","avito_links","avito_results","avito_history","avito_status","avito_search","avito_dates","avito_item"}
    assert error["isError"]


@pytest.mark.parametrize("name,args", [
    ("avito_search", {"query": "lamp", "city": "../profile"}),
    ("avito_search", {"query": "lamp", "city": "moskva", "limit": True}),
    ("avito_search", {"query": "lamp", "city": "moskva", "min_price": 500, "max_price": 100}),
    ("avito_item", {"id": "https://example.org/"}),
    ("avito_item", {"id": "123", "url": "https://example.org/"}),
    ("avito_dates", {"id":"123", "start":"2099-01-02", "end":"2099-01-01", "guests":2}),
    ("avito_dates", {"id":"123", "start":"2099-01-01", "end":"2099-01-02", "guests":2, "send":True}),
])
def test_rejected(name,args):
    with pytest.raises(ValueError):
        bridge.validate(name,args)


def test_offline(tmp_path,monkeypatch):
    monkeypatch.setattr(bridge,"ROOT",tmp_path)
    with pytest.raises(ValueError,match="Нет связи"):
        bridge.call("avito_search",{"city":"Москва","query":"лампа"})
    assert not list(tmp_path.iterdir())
