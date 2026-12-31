import ranking


def test_description_risks():
    assert ranking.defect("Еcть прoблема c зapядкой")
    assert ranking.defect("Заряжается только выключенным")
    assert not ranking.defect("Проблем с зарядкой нет")
    assert not ranking.defect("Без проблем с зарядкой")
    rows=[dict(id=str(n),price_rub=1,title="Air") for n in range(9)]
    details=[dict(id=str(n),description="Исправен") for n in range(7)]
    details[0]["description"]="а "*500+"не работает"
    result=ranking.review(rows,details)
    assert len(result["rows"])==5 and result["excluded"]==[["0","не работает"]]
    assert len(result["overview"])==3 and result["overview"][-1][-1] is False

def test_replacement(monkeypatch):
    import bridge
    rows=[dict(id=str(i),title="Air",price_rub=100) for i in range(7)]
    monkeypatch.setattr(ranking,"shortlist",lambda *a:dict(complete=True,rows=rows))
    original=bridge.call
    calls=[]
    def mock(name,args):
        assert name=="avito_details"
        calls.append(args["ids"])
        return dict(complete=True,rows=[dict(id=i,description="не заряжается" if i=="0" else "исправен") for i in args["ids"]])
    monkeypatch.setattr(bridge,"call",mock)
    result=original("avito_review",dict(batch="a"*32,ids=["0","2","1","3","4","5"]))
    assert calls==[["0","2","1","3","4"],["5"]]
    assert len(result["rows"])==5 and result["selected_rub"]["count"]==5

def test_notes_do_not_exclude():
    for text in ("Аккумулятор 90%, 68 циклов", "Комиссия по карте 15%", "0/100, по факту 90%"):
        assert not ranking.defect(text)

def test_overview_and_stats(monkeypatch):
    import pytest
    import bridge
    rows=[dict(id=str(n),title="Air",price_rub=p) for n,p in enumerate([10,20,None,90,0])]
    monkeypatch.setattr(ranking,"shortlist",lambda *a:dict(complete=True,rows=rows))
    args=dict(batch="a"*32)
    result=bridge.call("avito_review",args)
    assert len(result["overview"])==5 and result["prices_rub"]==dict(count=3,mean=40,median=20)
    assert ranking.price_summary([])["median"] is None
    for ids in (["8"],["2","2"]):
        with pytest.raises(ValueError):
            bridge.call("avito_review",dict(args,ids=ids))
