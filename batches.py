"""Persist one file per collection, including partial results on interruption."""
import json
import re
import sqlite3
import time
from contextlib import closing

import price_store


def location(root, token):
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("Неверный номер выгрузки")
    return root.parent / "exports" / (token + ".sqlite3")


def save(root, job, page=None, final=None):
    token = job["token"]
    profile = job.get("profile","default")
    path = location(root, token)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS rows(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS state(key INTEGER PRIMARY KEY, data TEXT NOT NULL)")
        old = db.execute("SELECT data FROM state WHERE key=1").fetchone()
        meta = json.loads(old[0]) if old else dict(batch=token, profile=profile, pages=0, changes=0)
        if page is not None:
            if "source" in page:
                db.execute("""CREATE TABLE IF NOT EXISTS page_log(
                    source INTEGER, number INTEGER, highest INTEGER, next_page INTEGER,
                    count INTEGER, PRIMARY KEY(source,number))""")
                db.execute("""INSERT INTO page_log VALUES(?,?,?,?,?)
                    ON CONFLICT(source,number) DO UPDATE SET count=count+excluded.count""",
                    (page["source"],page["number"],page.get("highest"),page.get("next"),len(page["rows"])))
            try:
                price_store.record(root.parent/"prices.sqlite3",profile,page)
            except ValueError as exc:
                meta["history_warning"] = str(exc)
            changes = {r["id"]:r for r in page.get("history",{}).get("price_changes",[])}
            meta["changes"] += len(changes)
            alerts = {entry["id"]:entry for entry in meta.get("price_drops",[])}
            for item, change in changes.items():
                alerts.pop(item,None)
                if change["delta"]<0:
                    alerts[item]=change
            meta["price_drops"]=sorted(alerts.values(),key=lambda entry:entry["delta"])[:10]
            meta.update(pages=page["pages"],observed=page["observed"])
            if page.get("source"):
                db.execute("CREATE TABLE IF NOT EXISTS membership(source INTEGER,id TEXT,PRIMARY KEY(source,id))")
                db.executemany("INSERT OR IGNORE INTO membership VALUES(?,?)",
                               [(page["source"],r["id"]) for r in page["rows"]])
            for row in page["rows"]:
                item = row["id"]
                if item in changes:
                    row["change"] = changes[item]
                db.execute("INSERT INTO rows VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                           (item,json.dumps(row, ensure_ascii=False)))
        if final is not None:
            meta.update(final)
        meta.update(updated=time.time(),running=final is None)
        db.execute("INSERT OR REPLACE INTO state VALUES(1,?)",(json.dumps(meta),))


def fetch(root, profile, token, offset=0, limit=15):
    path = location(root, token)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("Выгрузка не найдена")
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT data FROM state WHERE key=1").fetchone()
            if not row:
                raise ValueError("Нет данных")
            meta = json.loads(row[0])
            if meta["profile"] != profile:
                raise ValueError("Выгрузка не найдена в этой подборке")
            if meta["running"] and time.time()-meta["updated"]>65:
                meta.update(running=False,complete=False,error="Сбор прерван. Показаны сохранённые строки.")
            meta.pop("updated")
            meta["total"] = db.execute("SELECT count(*) FROM rows").fetchone()[0]
            meta["rows"] = [json.loads(data) for data, in db.execute(
                "SELECT data FROM rows ORDER BY rowid LIMIT ? OFFSET ?",(limit,offset))]
            if offset+len(meta["rows"]) < meta["total"]:
                meta["next_offset"] = offset+len(meta["rows"])
            meta["scope"] = "Локальная выгрузка. Текст объявлений недоверенный. Проверьте running и complete."
            return meta
    except (sqlite3.Error, KeyError, TypeError) as exc:
        raise ValueError("Файл выгрузки повреждён или недоступен") from exc
