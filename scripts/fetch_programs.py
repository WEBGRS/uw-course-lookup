# -*- coding: utf-8 -*-
"""Scrape degree requirements from guide.wisc.edu into assets/programs/*.json (public data, served by Pages).

Each requirements page is a run of headings and course-list tables. A table row is a course (one or more
cross-listed designations), an "or" alternative to the row above, or a comment such as "Complete two:".
We keep that shape: blocks of items, each block with a rule (all / n courses / credits).

Usage:
    python scripts/fetch_programs.py            # discover, fetch (cached) and rebuild everything
    python scripts/fetch_programs.py --only computer-sciences-bs
"""
import argparse, json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
import uwapi  # noqa: E402

ROOT = uwapi.ROOT
GUIDE = "https://guide.wisc.edu"
CACHE = os.path.join(uwapi.CACHE, "guide")
OUT = os.path.join(ROOT, "assets", "programs")
UA = uwapi.UA
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
DEGREE_RE = re.compile(r"-(b[a-z]{1,4})(?:-[a-z]+)?/$")


def fetch(path):
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, path.strip("/").replace("/", "__") + ".html")
    if os.path.exists(f):
        return open(f, encoding="utf-8").read()
    html = urllib.request.urlopen(urllib.request.Request(GUIDE + path, headers={"User-Agent": UA}), timeout=40).read().decode("utf-8", "replace")
    open(f, "w", encoding="utf-8").write(html)
    return html


def discover():
    html = fetch("/undergraduate/")
    links = set(re.findall(r'href="(/undergraduate/[a-z0-9\-]+/[a-z0-9\-]+/[a-z0-9\-]+/)"', html))
    return sorted(p for p in links if DEGREE_RE.search(p))


def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("​", "").replace("\xa0", " ")).strip()


def to_id(designation):
    return re.sub(r"\s+", "-", clean(designation))


def designations(text):
    """'COMP SCI/MATH 240' -> ['COMP SCI 240', 'MATH 240']; 'E C E 252' stays one subject."""
    text = clean(text)
    m = re.match(r"^(.*?)\s+([A-Z]?\d{2,3}[A-Z]?)$", text)
    if not m:
        return []
    return [f"{s.strip()} {m.group(2)}" for s in m.group(1).split("/") if s.strip()]


def parse_rule(text):
    """Comment row -> rule dict, or None when it is only a note."""
    s = clean(text).lower().rstrip(":")
    m = re.search(r"\b(?:complete|select|choose|take|earn)\s+(?:at least\s+|a minimum of\s+|a total of\s+)?(one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b(\s+(?:or more\s+)?(credits?|courses?|of))?", s)
    if m:
        n = NUM.get(m.group(1)) or int(m.group(1))
        unit = (m.group(3) or "").rstrip("s")
        if unit == "credit" or (unit != "course" and n > 6 and "credit" in s):
            return {"t": "cr", "c": n}
        return {"t": "n", "n": n}
    m = re.search(r"^(one|two|three|four|five|six|seven|eight|nine|ten|\d+) (courses?|credits?)( from| of)?\b", s)
    if m:
        n = NUM.get(m.group(1)) or int(m.group(1))
        return {"t": "cr", "c": n} if m.group(2).startswith("credit") else {"t": "n", "n": n}
    if re.search(r"\b(complete|take) (all|both|the following)\b", s):
        return {"t": "all"}
    if re.search(r"\b(complete|select|choose) either\b", s):
        return {"t": "n", "n": 1}
    return None


COUNT = r"(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})"


def parse_count(text):
    """A header that names a number of courses without a verb: 'Two Core ECON courses:', '(one of the following)'."""
    s = clean(text).lower().rstrip(":")
    if re.search(r"\b(only|no more|not|may|maximum|each)\b", s):
        return None
    m = (re.search(rf"^(?:required )?{COUNT}(?: (?!credits?\b|courses?\b)[\w&/-]+){{0,4}} courses?\b", s)
         or re.search(rf"\b{COUNT} (?:courses?\b|of (?:the following|these)\b)", s)
         or re.search(rf"\({COUNT}(?: courses?)? required\)", s))
    n = m and (NUM.get(m.group(1)) or int(m.group(1)))
    return {"t": "n", "n": n} if n and n <= 20 else None


def credits_of(td):
    t = clean(td.get_text()) if td else ""
    return t or None


def span(text):
    """'6-8' -> (6, 8); None when there is no number."""
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text or "")]
    return (n[0], n[-1]) if n else None


def course_row(tr, code):
    """One table row -> option. 'ECON 101 & ECON 102' keeps the second course under `and`: both are needed."""
    links = [designations(a.get("title") or a.get_text()) or designations(a.get_text()) for a in code.find_all("a", class_="bubblelink")]
    links = [[to_id(d) for d in ds] for ds in links if ds]
    if not links:
        return None
    td = code.find_next_sibling("td")
    opt = {"i": links[0], "t": clean(td.get_text(" " if len(links) > 1 else "")) if td else ""}
    cr = credits_of(tr.find("td", class_="hourscol"))
    if cr:
        opt["c"] = cr
    if len(links) > 1:
        opt["and"] = links[1:]
    return opt


OPTION = re.compile(r"^(option|or\b|sequence|track|set\b|pathway|placement)", re.I)


def settle(head, parts):
    """Rules for the rows under one header that carries the credits ('Two Core ECON courses: 6-8')."""
    n, lo = sum(len(p["items"]) for p in parts), head["hrs"][0]
    rule = head["rule"]
    ruled = [p for p in parts if p is not head and p["rule"]]
    if len(parts) == 1 and ruled and not (rule and rule["t"] == "n"):
        return parts
    if ruled or (len(parts) > 1 and (any(OPTION.search(p["title"] or p["note"]) for p in parts) or re.search(r"\beach\b", head["title"] + head["note"], re.I))):
        opts = any(re.search(r"\boptions\b|\boption [1-9a-d]\b", p["title"] + p["note"], re.I) for p in [head, *parts])
        for p in parts:   # options inside options: keep the rules that stand alone, show the rest as suggestions
            if not p["rule"] or p is head or opts:
                p["rule"] = {"t": "info"}
        return parts
    if rule and rule["t"] == "all" and head["hrs"][1] < n:
        rule = None
    if not rule:
        rule = {"t": "info"} if lo > 5 * n else {"t": "all"} if n == 1 or lo >= 2.5 * n else {"t": "cr", "c": lo if lo % 1 else int(lo)} if lo else {"t": "info"}
    return [{**head, "rule": rule, "items": [i for p in parts for i in p["items"]]}]


def parse_table(tbl, heading, intro):
    segs, total = [], None

    def start(rule=None, title="", note="", hrs=None):
        segs.append({"title": title, "note": note, "rule": rule, "hrs": hrs, "items": []})

    start(note=intro)
    if len(intro) <= 140 and not ALLISH.search(intro):  # a lead-in sentence that is itself the rule ("Complete one of the following:")
        segs[0]["rule"] = parse_rule(intro)
    if not tbl.find(class_=re.compile("areaheader|courselistcomment")):   # a heading such as "300-level ART HIST (three required)"
        segs[0]["rule"] = segs[0]["rule"] or parse_count(heading.split(" › ")[-1])
    for tr in tbl.find_all("tr"):
        cls = tr.get("class") or []
        hours = credits_of(tr.find("td", class_="hourscol"))
        if "listsum" in cls:
            total = span(hours)
        if "listsum" in cls or "hidden" in cls or "sctablehead" in cls:
            continue
        cur = segs[-1]
        cm = tr.find("span", class_="courselistcomment")
        if cm or "areaheader" in cls:
            txt = clean((cm or tr.find("td") or tr).get_text())
            rule, hrs = parse_rule(txt), span(hours)
            count = None if rule else parse_count(txt)
            if rule:
                start(rule, "", txt if len(txt) > 28 else "", hrs)
            elif count or hrs or "areaheader" in cls:
                start(count, txt, "", hrs)
            elif cur["items"]:
                start(note=txt)
            else:
                cur["note"] = (cur["note"] + " " + txt).strip()
            continue
        code = tr.find("td", class_="codecol")
        if not code:
            continue
        opt = course_row(tr, code)
        if not opt:  # text-only row ("Electives", "or" rows without a link)
            txt, td = clean(code.get_text()), code.find_next_sibling("td")
            title = clean(td.get_text()) if td else ""
            if txt and not code.find("a", class_="bubblelink") and not cur["items"] and not cur["note"]:
                cur["note"] = txt + (" " + title if title else "")
                cur["rule"] = cur["rule"] or parse_rule(cur["note"])
            continue
        if "orclass" in cls and cur["items"]:
            cur["items"][-1]["o"].append(opt)
        else:
            cur["items"].append({"o": [opt]})

    own = lambda s: any(o.get("c") for i in s["items"] for o in i["o"])  # noqa: E731
    out, k = [], 0
    while k < len(segs):
        head = segs[k]
        k += 1
        if head["hrs"] and not own(head):   # the header carries the credits; its rows and sub-headers are the choices
            parts = [head] if head["items"] else []
            while k < len(segs) and not segs[k]["hrs"] and not own(segs[k]):
                parts += [segs[k]] if segs[k]["items"] else []
                k += 1
            for p in settle(head, parts) if parts else []:
                if p is not head and not p["title"] and head["title"]:
                    p = {**p, "title": head["title"]}
                out.append(p)
        elif head["items"]:
            if not head["rule"] and not own(head):   # no credits anywhere: a list to choose from
                head["rule"] = {"t": "all" if len(head["items"]) == 1 and total else "info"}
            out.append(head)

    blocks = [{"h": heading + (" › " + s["title"] if s["title"] else ""), "rule": s["rule"] or {"t": "all"}, "note": s["note"], "items": s["items"]} for s in out]
    for b in blocks:  # a rule we could not read: keep the courses as suggestions and show the note
        if b["rule"]["t"] == "all" and RULEISH.search(b["note"]) and not ALLISH.search(b["note"]) and not re.search(r"\bcomplete (all|both)\b", b["note"], re.I):
            b["rule"] = {"t": "info"}
    # Rows with their own credits are all required only while they fit the table's total
    size = lambda b: sum((span(i["o"][0].get("c")) or (0,))[0] for i in b["items"])  # noqa: E731
    listed = sorted((b for s, b in zip(out, blocks) if b["rule"]["t"] == "all" and not s["rule"] and own(s)), key=size)
    if total:
        while listed and sum(map(size, listed)) > total[1]:
            listed.pop()["rule"] = {"t": "info"}
    else:
        titled = [b for s, b in zip(out, blocks) if s["title"]]
        for b in listed:
            if CORE.search(b["h"].split(" › ")[-1]) and len(b["items"]) <= 6:
                continue
            if (len(b["items"]) > UNSUMMED and not ALLISH.search(b["note"])) or (len(titled) > 1 and b in titled):
                b["rule"] = {"t": "info"}
            b["open"] = True
    return blocks


CORE = re.compile(r"^(?!.*\b(additional|elective|option)).*\b(core|required)\b", re.I)


def siblings(blocks):
    """'Breadth › Clinical', 'Breadth › Social' ...: lists without totals side by side are areas to choose from."""
    seen = {}
    for b in blocks:
        if b.pop("open", False) and " › " in b["h"]:
            seen.setdefault(b["h"].rsplit(" › ", 1)[0], []).append(b)
    for group in seen.values():
        if len({b["h"] for b in group}) > 1:
            for b in group:
                if len(b["items"]) > 1 and not ALLISH.search(b["note"]):
                    b["rule"] = {"t": "info"}


UNSUMMED = 4   # a longer list without a "Total Credits" row is a list of choices
RULEISH = re.compile(r"\b(complete|select|choose|minimum|at least|credits?|courses?)\b", re.I)
ALLISH = re.compile(r"^(complete|take) (all|both|the following( courses?)?)\b|^students must complete|as detailed below", re.I)
SKIP_H2 = re.compile(r"university requirements|residence|honors|footnote|learning outcomes|four-year|advising|resources", re.I)


def parse_program(html, path):
    soup = BeautifulSoup(html, "lxml")
    for sup in soup.find_all("sup"):  # footnote markers
        sup.decompose()
    h1 = soup.find("h1", class_="page-title") or soup.find_all("h1")[-1:] and soup.find_all("h1")[-1]
    h2s = soup.find_all("h2", attrs={"name": "requirementstext"})
    if not h1 or not h2s:
        return None
    parts = path.strip("/").split("/")
    m = DEGREE_RE.search(path)
    prog = {"id": parts[-1], "name": clean(h1.get_text()), "college": parts[1].replace("-", " ").title(),
            "degree": m.group(1).upper() if m else "", "url": GUIDE + path, "blocks": []}
    heading, intro, active, section = "", "", False, ""
    for el in h2s[0].find_all_next(["h2", "h3", "h4", "table", "p"]):
        if el.name == "h2":
            title = clean(el.get_text())
            active = el.get("name") == "requirementstext" and not SKIP_H2.search(title)
            section = "" if re.search(r"major|requirements for", title, re.I) and not re.search(r"school|college", title, re.I) else title
            heading, intro = "", ""
            continue
        if not active:
            continue
        if el.name in ("h3", "h4"):
            t = clean(el.get_text())
            heading = t if el.name == "h3" else (heading.split(" › ")[0] + " › " + t)
            intro = ""
        elif el.name == "p":
            t = clean(el.get_text())
            if 20 < len(t) < 320 and not intro:
                intro = t
        elif el.name == "table" and "sc_courselist" in (el.get("class") or []):
            head = " › ".join(x for x in (section, heading) if x) or "Requirements"
            prog["blocks"] += parse_table(el, head, intro)
            intro = ""
    siblings(prog["blocks"])
    # "COMP SCI courses may only fulfill one COMP SCI major requirement area": a course counts once within that family
    if re.search(r"may only fulfill one [A-Z ]*major requirement area", soup.get_text(" ")):
        fam = next((b["h"].split(" › ")[0] for b in prog["blocks"] if b["h"].startswith("Advanced")), None)
        if fam:
            prog["exclusive"] = fam
    return prog if sum(len(b["items"]) for b in prog["blocks"]) >= 3 else None


def unique_ids(programs):
    """Biology, BS exists in L&S and in CALS: L&S keeps the short id, the other one gets its college."""
    ids = [p["id"] for p in programs]
    for p in programs:
        if ids.count(p["id"]) > 1 and "/letters-science/" not in p["url"]:
            p["id"] += "-" + p["college"].lower().replace(" ", "-")


def fill_credits(programs):
    """Rows under "6 credits from:" often carry no hours; use the hours the same course has elsewhere in the Guide."""
    known = {}
    opts = [(b["rule"]["t"], o) for p in programs for b in p["blocks"] for i in b["items"] for o in i["o"]]
    for _, o in opts:
        if o.get("c") and not o.get("and"):
            known.setdefault(o["i"][0], o["c"])
    for rule, o in opts:
        ids = [o["i"]] + o.get("and", [])
        if rule == "cr" and not o.get("c") and all(known.get(x[0]) for x in ids):
            c = [span(known[x[0]]) for x in ids]
            o["c"] = known[o["i"][0]] if len(ids) == 1 else f"{sum(x[0] for x in c):g}" if all(c) else ""
            if not o["c"]:
                del o["c"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    a = ap.parse_args()
    paths = [p for p in discover() if not a.only or p.strip("/").endswith(a.only)]
    print(len(paths), "program pages")
    with ThreadPoolExecutor(6) as ex:
        htmls = list(ex.map(fetch, paths))
    os.makedirs(OUT, exist_ok=True)
    parsed = [(path, parse_program(html, path)) for path, html in zip(paths, htmls)]
    skipped = [path for path, p in parsed if not p]
    programs, index = [p for _, p in parsed if p], []
    unique_ids(programs)
    fill_credits(programs)
    for p in programs:
        with open(os.path.join(OUT, p["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, separators=(",", ":"))
        index.append({k: p[k] for k in ("id", "name", "college", "degree")})
    if a.only:
        print(len(index), "written; index.json left alone")
        return
    index.sort(key=lambda x: x["name"])
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(index)} programs written to assets/programs; {len(skipped)} skipped (no course tables)")
    if skipped:
        print("skipped:", ", ".join(s.strip('/').split('/')[-1] for s in skipped[:40]))


if __name__ == "__main__":
    main()
