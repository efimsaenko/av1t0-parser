import batches
from verify_batch import audit


def test_page_evidence(tmp_path):
    root = tmp_path / "queue"
    job = dict(profile="demo", token="f"*32)
    path = batches.location(root,job["token"])
    for source, last in [(1,3),(2,2)]:
        for i in range(1,last+1):
            page = dict(source=source, number=i, highest=last, pages=i, observed=f"2030-01-0{i}T12:00:00Z",
                        rows=[dict(id=str(i),title="Example",price=500)])
            if i<last:
                page["next"] = i+1
            batches.save(root,job,page)
    assert not audit(path)["verified"]
    batches.save(root,job,final=dict(pages=5,complete=True,sources=[{"source":1},{"source":2}]))
    report = audit(path)
    assert report["verified"] and report["unique"]==3 and report["duplicates"]==2
    batches.save(root,job,final=dict(pages=5,complete=False,error="ACCESS_STOP"))
    assert not audit(path)["verified"]
