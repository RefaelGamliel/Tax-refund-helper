# form135_builder/registry.py
# Official names of non-profits (amutot) and public benefit companies, by number.
# The whole public registry is kept in this folder, so looking up a receipt never sends anything out.
#
#   python -m form135_builder.registry      downloads it again (source: data.gov.il, Ministry of Justice)
import gzip
import json
import os
import re
from functools import lru_cache

PATH = os.path.join(os.path.dirname(__file__), "data", "institutions.tsv.gz")
API = "https://data.gov.il/api/3/action/datastore_search"
SOURCES = (("be5b7935-3922-45d4-9638-08871b17ec95", "מספר עמותה", "שם עמותה בעברית"),
           ("85e40960-5426-4f4c-874f-2d1ec1b94609", "מספר חלצ", "שם חלצ בעברית"))


def tidy(name) -> str:
    """The registry writes ~ for a quote mark, and ends most names with (ע~ר)."""
    name = re.sub(r"\(\s*(?:ע|חל)\W{0,2}[רצ]?\s*\)?\s*$|\(\s*(?:ע|חל)~[רצ]\s*\)?", " ", name or "").replace("~", '"')
    return re.sub(r'\s+ע"ר$', "", " ".join(name.split())).strip(" -")


def plain(name) -> str:
    """For comparing names: letters and digits only."""
    return " ".join(re.sub(r"[\"'׳״`]", "", re.sub(r"[-–.,()/]", " ", name)).split())


@lru_cache(maxsize=1)
def _names() -> dict:
    try:
        with gzip.open(PATH, "rt", encoding="utf-8") as f:
            return dict(line.rstrip("\n").split("\t", 1) for line in f)
    except OSError:
        return {}


@lru_cache(maxsize=1)
def _known() -> frozenset:
    return frozenset(plain(n) for n in _names().values())


def official_name(number) -> str:
    return _names().get(re.sub(r"\D", "", number or ""), "")


def is_official(name) -> bool:
    return bool(name) and plain(name) in _known()


def download():
    import urllib.parse
    import urllib.request
    names = {}
    for resource, number, name in SOURCES:
        offset, total = 0, 1
        while offset < total:
            query = urllib.parse.urlencode({"resource_id": resource, "limit": 20000, "offset": offset,
                                            "fields": f"{number},{name}", "sort": "_id"})
            request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "Mozilla/5.0"})
            result = json.load(urllib.request.urlopen(request, timeout=90))["result"]
            if not result["records"]:
                break
            names.update((str(r[number]).strip(), tidy(r[name])) for r in result["records"])
            offset, total = offset + len(result["records"]), result["total"]
    save(names)


def save(names):
    rows = sorted((k, v) for k, v in names.items() if re.fullmatch(r"\d{9}", k) and v)
    if len(rows) < 50_000:
        raise ValueError("the registry looks incomplete, keeping the old file")
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
        f.write("".join(f"{k}\t{v}\n" for k, v in rows).encode("utf-8"))


if __name__ == "__main__":
    download()
    print(f"{len(_names())} institutions")
