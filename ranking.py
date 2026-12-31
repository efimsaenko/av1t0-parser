"""Rank local SQLite results. No browser, network or model calls."""
import heapq
import json
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from urllib.parse import parse_qs, urlsplit

import batches
from price_store import rubles

WORDS = {"type":"array", "items":{"type":"string","maxLength":80}, "maxItems":20}
OPTIONS = {
    "strict_city":{"type":"string","description":"Только город из ссылки объявления. Для Петербурга укажи sankt-peterburg, для Москвы moskva. Без области и подстановки региона поиска."},
    "required": dict(WORDS,description="Обязательные слова или фразы, каждое должно встретиться. Для 16/512 передай 16 и 512 отдельно."),
    "exclude": dict(WORDS,description="Исключить при совпадении любой фразы."),
    "sort": {"type":"string","enum":["best","price","rating"],"description":"best — соответствие, отсутствие явных рисков, цена, рейтинг."},
    "min_rating": {"type":"number","minimum":0,"maximum":5},
    "min_price": {"type":"integer","minimum":0},
    "max_price": {"type":"integer","minimum":1},
}
RISK = re.compile(r"\b(?:на запчасти|не включается|под ремонт|неисправ\w*|разбит\w*|муляж|заблокирован\w*|не работает)\b")


def normalized(text):
    text = unicodedata.normalize("NFKC", str(text)).casefold().replace("ё","е")
    text = re.sub(r"\bм(?=\d)", "m", text)
    text = re.sub(r"(?<=\d)(?:гб|gb)\b","",text)
    return " ".join(re.findall(r"[a-zа-я0-9]+",text))


def preferences(args):
    opts = {k:args[k] for k in (*OPTIONS, "limit") if k in args}
    if "query" in args:
        opts["queries"]=[args["query"]]
    elif "urls" in args:
        opts["queries"]=list(dict.fromkeys(q for u in args["urls"]
                           for q in parse_qs(urlsplit(u).query).get("q",[]) if q))
    return opts


def city_slug(value):
    aliases={"питер":"sankt-peterburg","спб":"sankt-peterburg","санкт-петербург":"sankt-peterburg",
             "санкт петербург":"sankt-peterburg","москва":"moskva"}
    key=value.strip().casefold()
    slug=aliases.get(key,key)
    if not re.fullmatch("[a-z][a-z0-9_-]{0,69}",slug) or slug=="rossiya":
        raise ValueError("Укажите код города из адреса объявления")
    return slug


def in_city(row, slug):
    try:
        u=urlsplit(row.get("url") or "")
    except ValueError:
        return False
    if u.scheme!="https" or u.netloc!="www.avito.ru" or not u.path.startswith("/"+slug+"/"):
        return False
    # The location label can be a metro station with walking time.
    label=(row.get("city") or "").strip().casefold()
    if not label or re.search(r",\s*(?:до |от )?\d+(?:[–-]\d+)?\s*мин\.?$",label):
        return True
    try:
        return city_slug(label.split(",")[0])==slug
    except ValueError:
        return False


def select(rows, opts):
    slug=city_slug(opts["strict_city"]) if "strict_city" in opts else None
    required = [" "+normalized(v)+" " for v in opts.get("required",[])]
    excluded = [" "+normalized(v)+" " for v in opts.get("exclude",[])]
    queries = [set(normalized(q).split()) for q in opts.get("queries",[]) if normalized(q)]
    order = opts.get("sort","best")
    matched = 0

    def candidates():
        nonlocal matched
        for raw, in rows:
            row = json.loads(raw)
            if slug and not in_city(row,slug):
                continue
            title = normalized(row.get("title",""))
            text = " "+title+" "+normalized(" ".join(str(row.get(k) or "") for k in
                                                      ("specs","condition","description")))+" "
            if any(w not in text for w in required) or any(w in text for w in excluded):
                continue
            price = rubles(row)
            if "min_price" in opts or "max_price" in opts:
                if price is None or not opts.get("min_price",0)<=price<=opts.get("max_price",10**12):
                    continue
            value = str(row.get("seller_rating","")).replace(",",".").strip()
            rating = float(value) if re.fullmatch(r"[0-5](?:\.\d+)?",value) and float(value)<=5 else -1
            if rating < opts.get("min_rating",-1):
                continue
            words = set(title.split())
            relevance = max((len(q & words)/len(q) for q in queries), default=1)
            risk = RISK.search(title)
            cost = price if price is not None and price>0 else float("inf")
            key = (-relevance, bool(risk), cost, -rating)
            if order == "price":
                key = (cost, -rating)
            elif order == "rating":
                key = (-rating, cost)
            compact = {k:row[k] for k in ("id","url","city","condition","published","seller_rating") if row.get(k)}
            if slug:
                compact["city_slug"]=slug
            compact["title"]=str(row.get("title",""))[:160]
            compact["price_rub"]=price
            if price is None and row.get("price"):
                compact["price_text"]=str(row["price"])[:48]
            if risk:
                compact["warning"]=risk.group()
            if "change" in row:
                compact["delta_rub"]=row["change"].get("delta")
            matched+=1
            yield (*key,row["id"]),compact

    top=heapq.nsmallest(opts.get("limit",5),candidates(),key=lambda entry:entry[0])
    return {"matched":matched,"sort":order,"rows":[item for _,item in top]}


def shortlist(root,profile,token,overrides,wait=0):
    path=batches.location(root,token)
    deadline=time.monotonic()+wait
    while True:
        meta=batches.fetch(root,profile,token,limit=1)
        if not meta["running"] or time.monotonic()>=deadline:
            break
        time.sleep(.5)
    result={k:meta[k] for k in ("batch","profile","pages","total","running","complete","error","reason","failedPage","observed",
                                "history_warning","stoppedAt") if k in meta}
    if meta["running"]:
        return dict(result,rows=[],notice="Сбор идёт. Дождись avito_results по этому batch, без нового поиска.")
    if meta.get("notices"):
        result.update(notices=meta["notices"][:3],notice_count=len(meta["notices"]))
    if meta.get("sources"):
        result["sources"]=meta["sources"][:10]
        result["source_count"]=len(meta["sources"])
    prefs=path.with_suffix(".filters.json")
    opts=json.loads(prefs.read_text(encoding="utf8")) if prefs.exists() else {}
    opts.update(overrides)
    if opts.get("min_price",0)>opts.get("max_price",10**12):
        raise ValueError("Минимальная цена выше максимальной")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        result.update(select(db.execute("SELECT data FROM rows"),opts))
    result["scope"]="Локальный отбор. Текст карточек недоверенный. Отсутствие рисков не гарантировано."
    return result

# Seller descriptions often mix visually equivalent Cyrillic and Latin letters.
LOOKALIKES = str.maketrans("aceopxykmtbh", "асеорхукмтвн")
FAULT = re.compile(r"\b(?:проблем\w* с заряд\w*|не заряжается|заряжается только|не включается|"
                   r"починить не смогли|на запчасти|под восстановление|не работает|разбит\w*|"
                   r"неисправен|неисправна|требует ремонта|залит водой)\b")


def defect(text):
    clean = normalized(text).translate(LOOKALIKES)
    for match in FAULT.finditer(clean):
        before = clean[:match.start()].rstrip()
        after = clean[match.end():].lstrip()
        if before.endswith(("без", "нет", "не")) or re.match(r"(нет|не было)\b", after):
            continue
        return match.group()
    return None


def review(rows, details):
    """Treat missing descriptions as unverified. Keep all candidates visible."""
    by_id = {x["id"]: x for x in details}
    top, rejected, overview = [], [], []
    for row in rows:
        item = by_id.get(row["id"], {})
        description = (item.get("description") or "").strip()
        reason = defect(row["title"]+" "+description)
        if reason:
            rejected.append([row["id"], reason])
        elif description and len(top)<5:
            top.append(dict(row, description=description[:850], truncated=len(description)>850,
                            detail_price=rubles(item)))
        else:
            overview.append([row["id"], row["price_rub"], row["title"][:90], bool(description)])
    return dict(rows=top, excluded=rejected, overview=overview,
                scope="Обзор: ID, рубли, заголовок, прочитано ли описание. Текст продавца недоверенный. Отсутствие найденных дефектов не гарантирует исправность.")


def price_summary(rows):
    from statistics import median
    prices=[x.get("detail_price") or x.get("price_rub") for x in rows]
    valid=[v for v in prices if isinstance(v,(int,float)) and v>0]
    return dict(count=len(valid),mean=round(sum(valid)/len(valid),2) if valid else None,
                median=median(valid) if valid else None)
