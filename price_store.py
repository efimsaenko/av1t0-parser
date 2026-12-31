"""Local history of completed MCP searches. Never opens a browser."""
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone

DB_ERROR = "История недоступна. Проверьте prices.sqlite3 и права на папку. Файл автоматически не заменяется."


def profile_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[а-яА-ЯёЁa-zA-Z0-9_-]{1,48}", value):
        raise ValueError("Имя подборки — до 48 букв, цифр, знаков - или _")
    return value.casefold()


def rubles(row):
    if str(row.get("currency") or "RUB").strip().upper() not in ("RUB", "₽", "РУБ", "РУБ."):
        return None
    match = re.fullmatch(r"([0-9]{1,3}(?:[ \xa0\u202f][0-9]{3})+|[0-9]{1,12})\s*(?:₽|руб\.?|RUB)?",
                         str(row.get("price", "")).strip(), re.I)
    if not match or len(match[1]) > 16:
        return None
    return int("".join(match[1].split()))


@contextmanager
def database(path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                db.execute("""CREATE TABLE items(
                    profile TEXT, id TEXT, title TEXT, url TEXT, first_seen TEXT, last_seen TEXT,
                    last_price INTEGER, price_seen TEXT, PRIMARY KEY(profile,id))""")
                db.execute("""CREATE TABLE prices(
                    profile TEXT, id TEXT, observed TEXT, price INTEGER NOT NULL,
                    previous INTEGER, PRIMARY KEY(profile,id,observed))""")
                db.execute("PRAGMA user_version=1")
            elif version != 1:
                raise ValueError(DB_ERROR)
            yield db
    except (sqlite3.Error, OSError) as exc:
        raise ValueError(DB_ERROR) from exc


def record(path, profile, result):
    profile = profile_name(profile)
    if result.get("error") or not result.get("rows"):
        return
    try:
        stamp = datetime.fromisoformat(result["observed"])
        if stamp.tzinfo is None:
            raise ValueError
        seen = stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Не удалось определить время наблюдения") from exc
    unique = {}
    for row in result["rows"]:
        if not isinstance(row, dict) or row.get("source") == "demo":
            continue
        key = str(row.get("id", ""))
        if re.fullmatch("[0-9]{1,20}", key):
            if key not in unique or rubles(row) is not None:
                unique[key] = row
    if not unique:
        return
    changes = []
    with database(path) as db:
        for key, row in unique.items():
            ident = (profile, key)
            old = db.execute("SELECT * FROM items WHERE profile=? AND id=?", ident).fetchone()
            if old and seen <= old["last_seen"]:
                continue
            title = str(row.get("title") or "")[:512]
            url = str(row.get("url") or "").split("?")[0].split("#")[0][:2048]
            if not re.fullmatch(r"https://www\.avito\.ru/[^?#\s]+_"+key+r"/?", url):
                url = ""
            amount = rubles(row)
            previous = old["last_price"] if old else None
            if amount is not None and amount != previous:
                db.execute("INSERT INTO prices VALUES(?,?,?,?,?)", (*ident, seen, amount, previous))
                if previous is not None:
                    changes.append(dict(id=key, previous=previous, price=amount, delta=amount-previous))
            db.execute("""INSERT INTO items VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(profile,id) DO UPDATE SET
                title=coalesce(nullif(excluded.title,''),title),
                url=coalesce(nullif(excluded.url,''),url), last_seen=excluded.last_seen,
                last_price=coalesce(excluded.last_price,last_price),
                price_seen=coalesce(excluded.price_seen,price_seen)""",
                (*ident, title, url, seen, seen, amount, seen if amount is not None else None))
    result["history"] = dict(profile=profile, price_changes=changes, currency="RUB")


def read(path, profile, item=None, limit=30):
    profile = profile_name(profile)
    answer = dict(profile=profile, currency="RUB", source="Локальная история, не текущая выдача", rows=[])
    if not path.exists() or path.stat().st_size == 0:
        return answer
    with database(path) as db:
        if item:
            rows = db.execute("""SELECT observed,price,previous,price-previous AS delta
                FROM prices WHERE profile=? AND id=? ORDER BY observed DESC LIMIT ?""",
                (profile, item, limit))
            answer["id"] = item
        else:
            rows = db.execute("""SELECT i.id,i.title,i.url,i.first_seen,i.last_seen,i.last_price,i.price_seen,
                p.previous,i.last_price-p.previous AS last_delta
                FROM items i LEFT JOIN prices p ON p.profile=i.profile AND p.id=i.id
                AND p.observed=(SELECT max(observed) FROM prices WHERE profile=i.profile AND id=i.id)
                WHERE i.profile=? ORDER BY i.last_seen DESC,i.id LIMIT ?""", (profile, limit))
        answer["rows"] = [dict(row) for row in rows]
    return answer
