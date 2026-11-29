# Usage: python3 tools/gen_app_spec.py <decrypted www folder of the MCZ Maestro app> <output json>
"""Generate a machine readable description of the MCZ Maestro app pages.

Input: the decrypted web assets of the Android app (index.html, js/variabili.js).
Output: JSON with database pages, selects and menus. Only facts needed for
interoperability (cell numbers, byte sizes, ranges, labels) are extracted.
"""
import json
import re
import sys

www, out = sys.argv[1], sys.argv[2]
idx = open(f"{www}/index.html", encoding="utf-8", errors="replace").read()
lang = open(f"{www}/js/variabili.js", encoding="utf-8", errors="replace").read()


def lang_block(code):
    keys = [(m.start(), m.group(1)) for m in re.finditer(r'"([a-z]{2})"\s*:\s*\[', lang)]
    for i, (pos, k) in enumerate(keys):
        if k == code:
            return lang[pos:keys[i + 1][0] if i + 1 < len(keys) else len(lang)]
    return ""


def labels(code):
    res = {}
    for m in re.finditer(r'"id":"([^"]+)","text":"((?:[^"\\]|\\.)*)"', lang_block(code)):
        text = m.group(2).replace('\\"', '"').replace("<![CDATA[", "").replace("]]>", "")
        text = re.sub(r"<br\s*/?>", " ", text, flags=re.I).strip()
        for sel in m.group(1).split(","):
            res[sel.strip()] = text
    return res


LBL = {c: labels(c) for c in ("de", "en", "it")}


def find_label(page, cls, fallback=""):
    out_ = {}
    for code, table in LBL.items():
        for sel, text in table.items():
            if re.search(r"#" + re.escape(page) + r"\b.*\." + re.escape(cls) + r"\b", sel):
                out_[code] = text
                break
    if fallback and "it" not in out_:
        out_["it"] = fallback
    return out_


def page_block(page):
    s = idx.find(f'<div id="{page}"')
    if s < 0:
        return ""
    e = idx.find('<div id="sub-', s + 10)
    return idx[s:e if e > 0 else len(idx)]


def strip_comments(html):
    return re.sub(r"<!--.*?-->", "", html, flags=re.S)


DB_PAGES = {
    2: ("sub-parametri-ventilatore-fumi", 1),
    3: ("sub-parametri-coclea", 1),
    4: ("sub-parametri-tempi", 1000),
    5: ("sub-parametri-temperature", 1),
    6: ("sub-parametri-active", 1),
    7: ("sub-parametri-generali", 1),
    8: ("sub-parametri-ventilatori-ambiente", 1),
}

spec = {"db_pages": {}, "selects": {}, "menus": {}, "pages": {}}

for block_no, (page, divisor) in DB_PAGES.items():
    html = strip_comments(page_block(page))
    if not html:
        continue
    title = re.search(r"<h4[^>]*>([^<]*)</h4>", html)
    fields = []
    attr = lambda tag, name: (re.search(name + r'="([^"]*)"', tag) or [None, None])[1]
    for m in re.finditer(r'<label class="(label-indice-(\d+))"[^>]*>([^<]*)</label>', html):
        cls, index, it_label = m.groups()
        rest = html[m.end():m.end() + 800]
        value = next((t for t in re.findall(r"<input[^>]*>", rest) if re.search(r"\bindice-" + index + r"\b", t)), None)
        button = next((t for t in re.findall(r"<input[^>]*>", rest) if "write-banca-dati" in t), None)
        if not value or not button or not (attr(value, "id") or "").isdigit():
            continue
        before = html[:m.start()]
        heading = re.findall(r"<h4([^>]*)>([^<]*)</h4>", before)
        section = {}
        if heading:
            hcls = re.search(r'class="([^"]+)"', heading[-1][0])
            section = find_label(page, hcls.group(1), heading[-1][1].strip()) if hcls else {"it": heading[-1][1].strip()}
        row_start = before.rfind('<div class="row')
        adaptive = "modalita-adattiva" in before[row_start:row_start + 200]
        fields.append({
            "section": section, "adaptive": adaptive,
            "index": int(index), "cell": int(attr(value, "id")), "bytes": int(attr(button, "byte") or 1),
            "min": int(attr(button, "min") or 0), "max": int(attr(button, "max") or 0),
            "label": find_label(page, cls, it_label.strip()),
        })
    spec["db_pages"][str(block_no)] = {
        "page": page,
        "title": find_label(page, "title-" + page.replace("sub-", ""), title.group(1).strip() if title else page),
        "divisor": divisor,
        "fields": sorted(fields, key=lambda f: f["index"]),
    }

# every select with its options, keyed by page and class
for page in re.findall(r'<div id="(sub-[a-z0-9-]+)"', idx):
    html = strip_comments(page_block(page))
    for m in re.finditer(r'<select class="([a-z0-9-]+)"[^>]*>(.*?)</select>', html, re.S):
        opts = [{"value": v, "text": t.strip()} for v, t in re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)<', m.group(2))]
        if opts:
            spec["selects"][f"{page}.{m.group(1)}"] = opts

# menus
for menu in ("sub-settings", "sub-setbase", "sub-funzionalita", "sub-impostazioni", "sub-menu-tecnico", "sub-parametri"):
    html = page_block(menu)
    items = []
    for tag in re.finditer(r'<(?:h3|a)([^>]*)id="([a-z0-9-]+)"([^>]*)>([^<]*)<', html):
        iid = tag.group(2)
        lab = {}
        for code, table in LBL.items():
            for sel, text in table.items():
                if sel.endswith("#" + iid):
                    lab[code] = text
                    break
        items.append({"id": iid, "label": lab, "hidden": "hidden" in tag.group(0)})
    spec["menus"][menu] = items

# texts of single pages used by the panel (titles, info lines)
for code, table in LBL.items():
    for sel, text in table.items():
        m = re.match(r"#(sub-[a-z0-9-]+)\s+\.([a-z0-9-]+)$", sel)
        if m:
            spec["pages"].setdefault(m.group(1), {}).setdefault(m.group(2), {})[code] = text

json.dump(spec, open(out, "w"), ensure_ascii=False, indent=1, sort_keys=True)
print({k: len(v) for k, v in spec.items()}, {b: len(p["fields"]) for b, p in spec["db_pages"].items()})
