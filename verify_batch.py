"""Read-only local audit. Prints aggregate counts, never listing contents."""
import json
import sqlite3
import sys
from pathlib import Path


def audit(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        meta = json.loads(db.execute("SELECT data FROM state WHERE key=1").fetchone()[0])
        rows = db.execute("SELECT id,data FROM rows").fetchall()
        valid = all(str(json.loads(data).get("id")) == key for key, data in rows)
        log = db.execute("SELECT source,number,highest,next_page,count FROM page_log ORDER BY source,number").fetchall()
        sources = []
        for source in sorted({p[0] for p in log}):
            pages = [p for p in log if p[0] == source]
            highest = max(p[2] or 0 for p in pages)
            numbers = [p[1] for p in pages]
            contiguous = numbers == list(range(1, len(pages)+1))
            follows = all(p[3] == p[1]+1 for p in pages[:-1])
            terminal = pages[-1][3] is None
            sources.append(dict(source=source, pages=len(pages), highest_shown=highest,
                                rows=sum(p[4] for p in pages), first=numbers[0], last=numbers[-1],
                                verified=contiguous and follows and terminal and highest == numbers[-1]))
        verified = bool(sources and valid and meta.get("complete") and not meta.get("running")
                        and not meta.get("error") and not meta.get("notices")
                        and len(meta.get("sources", [])) == len(sources) and meta["pages"] == len(log)
                        and all(s["verified"] for s in sources))
        return dict(verified=verified, running=meta.get("running"), unique=len(rows),
                    duplicates=sum(p[4] for p in log)-len(rows), sources=sources)
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python verify_batch.py <path-to-batch.sqlite3>")
    try:
        report = audit(Path(sys.argv[1]))
    except (sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        raise SystemExit("Не удалось проверить журнал выгрузки") from exc
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["verified"] else 1)
