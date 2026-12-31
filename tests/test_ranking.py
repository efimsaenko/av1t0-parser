import json
import pytest
import bridge
import batches


@pytest.fixture
def saved(tmp_path,monkeypatch):
    root=tmp_path/"queue"
    monkeypatch.setattr(bridge,"ROOT",root)
    job={"profile":"home","token":"a"*32}
    rows=[dict(id=str(n),title="MacBook Air М4 16/512",price=90000-n*100,seller_rating="4,9",
               description="private-text",specs="long details") for n in range(1,21)]
    rows.extend([dict(id="21",title="MacBook Air M4 на запчасти 16/512",price=3000),
                 dict(id="22",title="Macbook Pro M4",price=5000),
                 dict(id="23",title="Macbook Air M4 8/256",price="от 6000 ₽")])
    page={"observed":"2030-01-01T01:00:00Z","pages":3,"rows":rows}
    batches.save(root,job,page)
    return job


def fetch(job,**opts):
    return bridge.call("avito_results",dict(profile=job["profile"],batch=job["token"],wait_seconds=0,**opts))


def test_shortlist(saved):
    assert fetch(saved)["rows"]==[]
    batches.save(bridge.ROOT,saved,final={"complete":True})
    result=fetch(saved,query="macbook air m4")
    assert result["total"]==23 and result["matched"]==23
    assert [r["id"] for r in result["rows"]]==["20","19","18","17","16"]
    assert "next_offset" not in result and "private-text" not in json.dumps(result)
    assert fetch(saved,raw=True,offset=1,limit=1)["rows"][0]["id"]=="2"


def test_filters_persist(saved):
    path=batches.location(bridge.ROOT,saved["token"]).with_suffix(".filters.json")
    bridge.write(path,dict(required=["m4","16","512"],exclude=["на запчасти"],max_price=88200,limit=2))
    batches.save(bridge.ROOT,saved,final={"complete":True})
    result=fetch(saved)
    assert result["matched"]==3 and len(result["rows"])==2
    assert fetch(saved,min_rating=5)["rows"]==[]
    assert fetch(saved,required=["M40"])["matched"]==0
    assert fetch(saved,exclude=[],sort="price")["rows"][0]["warning"]=="на запчасти"
    with pytest.raises(ValueError):
        fetch(dict(saved,profile="work"))


@pytest.mark.parametrize("extra",[{"required":"word"},{"sort":"sql"},{"min_rating":6},{"exclude":[""]}])
def test_bad_options(extra):
    with pytest.raises(ValueError):
        bridge.validate("avito_results",dict(batch="a"*32,**extra))


def test_strict_city():
    import ranking
    base="https://www.avito.ru/"
    rows=[(json.dumps(dict(id=str(i),title="Air",price=100+i,city=city,url=url)),)
          for i,(city,url) in enumerate([
              ("Москва",base+"moskva/noutbuki/test_1"),
              ("СПб",base+"murino/noutbuki/test_2"),
              ("СПб",None),
              ("Москва",base+"sankt-peterburg/noutbuki/test_4"),
              ("Маяковская, до 5 мин.",base+"sankt-peterburg/noutbuki/test_5"),
              (None,base+"sankt-peterburg/noutbuki/test_6"),
              (None,base+"sankt-peterburg_oblast/noutbuki/test_7")])]
    for city in ("СПб","Питер","Санкт-Петербург","sankt-peterburg"):
        result=ranking.select(rows,dict(strict_city=city,limit=5))
        assert [x["id"] for x in result["rows"]]==["4","5"]
    assert ranking.select(rows,dict(strict_city="kazan"))["rows"]==[]
