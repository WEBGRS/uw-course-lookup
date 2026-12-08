# -*- coding: utf-8 -*-
"""Scrape degree requirements from guide.wisc.edu into assets/programs/*.json (public data, served by Pages).

Each requirements page is a run of headings and course-list tables. A table row is a course (one or more
cross-listed designations), an "or" alternative to the row above, or a comment such as "Complete two:".
guide_rules.py reads the sentences, guide_blocks.py turns headings and tables into blocks: `rule` for one list
(all / n courses / credits / info = listed, not counted), `req` for a rule over several lists.

Usage:
    python scripts/fetch_programs.py            # discover, fetch (cached) and rebuild everything
    python scripts/fetch_programs.py --only computer-sciences-bs
"""
import argparse, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import unescape

from bs4 import BeautifulSoup, NavigableString

sys.path.insert(0, os.path.dirname(__file__))
import uwapi  # noqa: E402
from guide_blocks import CATALOG, aside, opt_credits, section, segments, span, table_rows, to_block  # noqa: E402
from guide_rules import read  # noqa: E402

ROOT = uwapi.ROOT
GUIDE = "https://guide.wisc.edu"
CACHE = os.path.join(uwapi.CACHE, "guide")
OUT = os.path.join(ROOT, "assets", "programs")
UA = uwapi.UA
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
    """Comment row -> rule dict, or None when it states no rule we can count."""
    r = read(text)
    if not r["ok"] or r["k"] not in ("all", "n", "cr"):
        return None
    return {"t": r["k"], **({k: r[k] for k in ("n", "c") if r.get(k)} if r["k"] != "all" else {})}


def credits_of(td):
    t = clean(td.get_text()) if td else ""
    return t or None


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


def footnotes(tag):
    """Text of the footnotes a header or row points at."""
    out = []
    for sup in tag.find_all(attrs={"data-foot": True}):
        out.append(sup["data-foot"])
    return out


def table_segments(tbl):
    return segments(table_rows(tbl, course_row, credits_of, clean, footnotes))


def parse_table(tbl, heading, intro):
    """Blocks of one table under a heading."""
    node = {"title": heading, "body": ([("p", intro)] if intro else []) + [("t", tbl)]}
    return [to_block(n, "") for n in section(node, table_segments)]


SKIP_H2 = re.compile(r"university (?:general education |degree )?requirements|residence|honors|footnote|learning outcomes|four-year|advising|resources|quality of work|gpa and other|certification|licens|summary of|program structure", re.I)
MAX_INTRO = 1200


def link_footnotes(soup):
    """Replace footnote markers by the note they point at (kept in an attribute), so titles stay clean."""
    lists = [(dl, {clean(dt.get_text()): clean(dt.find_next_sibling("dd").get_text()) for dt in dl.find_all("dt") if dt.find_next_sibling("dd")}) for dl in soup.find_all("dl", class_="sc_footnotes")]
    order = {id(el): i for i, el in enumerate(soup.find_all(True))}
    for sup in soup.find_all("sup"):
        here, text = order.get(id(sup), 0), []
        for num in re.findall(r"\d+", sup.get_text()):
            text += next(([d[num]] for dl, d in lists if order[id(dl)] > here and num in d), [])
        mark = soup.new_tag("span")
        if text and not sup.find_parent("dl"):
            mark["data-foot"] = " ".join(text)
        sup.replace_with(mark)


def wrap_loose_text(soup):
    """Sentences the Guide prints in a <div> or <pre>, or straight into the page, become paragraphs."""
    block = re.compile(r"^(?:h[1-6]|table|p|[uod]l|div|pre|li)$")
    for box in soup.find_all(["div", "pre", "body"]):
        if box.find_parent(["table", "li", "dl", "p"]):
            continue
        if box.name != "body" and not box.find(block):
            box.name = "p"
            continue
        run = []
        for el in list(box.children) + [None]:
            if el is not None and (type(el) is NavigableString or el.name in ("a", "span", "strong", "em", "b", "i", "u") and not el.find(block)):
                run.append(el)
                continue
            if clean("".join(x if isinstance(x, str) else x.get_text() for x in run)):
                p = soup.new_tag("p")
                run[0].insert_before(p)
                for x in run:
                    p.append(x.extract())
            run = []


def outline(soup, h2s):
    """[(h2 title, node)]: headings as a tree, each with its paragraphs, tables and detail rows in page order."""
    out, stack = [], []
    for el in [h2s[0]] + h2s[0].find_all_next(["h2", "h3", "h4", "h5", "h6", "table", "p", "li"]):
        if el.name == "h2":
            title = clean(el.get_text())
            stack = []
            if el.get("name") == "requirementstext" and not SKIP_H2.search(title):
                stack = [(2, {"title": title, "body": []})]
                out.append(stack[0][1])
            continue
        if not stack or el.find_parent("table") or el.find_parent("dl"):
            continue
        if el.name[0] == "h":
            lvl, node = int(el.name[1]), {"title": clean(el.get_text()), "body": []}
            while stack[-1][0] >= lvl:
                stack.pop()
            for f in footnotes(el):
                node["body"].append(("p", f))
            stack[-1][1]["body"].append(("h", node))
            stack.append((lvl, node))
        elif el.name == "table":
            cls = el.get("class") or []
            if "sc_courselist" in cls:
                stack[-1][1]["body"].append(("t", el))
            elif "sc_sctable" in cls:
                rows = [[clean(td.get_text(" ")) for td in tr.find_all("td")] for tr in el.find_all("tr")]
                stack[-1][1]["body"].append(("d", {r[0]: r[1] for r in rows if len(r) == 2}))
        elif not (el.name == "p" and el.find_parent("li")):
            t = clean(el.get_text())
            if t and len(t) < MAX_INTRO:
                stack[-1][1]["body"].append(("p", t))
                for f in footnotes(el):
                    if re.match(r"a maximum of \w+ courses\b.*\boverall\b", f, re.I):      # "three elementary courses in the major, overall"
                        stack[-1][1]["body"].append(("p", f))
    return out


def is_college(title):
    return bool(re.search(r"school|college", title, re.I))


# "BIOCORE 381 and 383 may count toward both ...": these courses may meet two requirements
TWICE = re.compile(r"\b(?:counts?|used?|taken|satisf\w+|fulfill|meet|apply|count)\b.*\b(?:both|also)\b|\b(?:can|may) (?:also )?double.count|\balso (?:count|be used)", re.I)
BOTH = re.compile(r"\b(?:fulfills?|satisf\w+|counts?|meets?)(?: for| towards?)? both\b|\bmay (?:also )?be used to fulfill the [\w ]+ requirement (?:below|above)", re.I)
NEVER = re.compile(r"\b(?:not|cannot|only|either)\b", re.I)


def course_ids(s):
    return [to_id(f"{m[0].strip()} {m[1]}") for m in re.findall(r"((?:[A-Z&]+ ?)+(?:/(?:[A-Z&]+ ?)+)*) (\d{3})\b", s)]


def shared(node, prog):
    """Courses and blocks the Guide lets count twice."""
    for kind, x in node["body"]:
        if kind == "h":
            shared(x, prog)
        elif kind == "p":
            for s in re.split(r"(?<=[.;])\s+", x):
                if not TWICE.search(s) or NEVER.search(s.split(", but ")[0]) or re.search(r"universit|college|general education", s, re.I):
                    continue
                ids = course_ids(s)
                if ids:
                    prog.setdefault("twice", []).extend(i for i in ids if i not in prog.get("twice", []))
                else:       # "Chronological Breadth courses may also count toward ...": the first list named is free
                    for b in prog["blocks"]:
                        names = [n for n in b["h"].split(" › ") if len(n) > 5]
                        if node["title"] in names and "this requirement" in s.lower() or any(s.lower().startswith(re.sub(r" courses$", "", n.lower())) for n in names):
                            b.pop("x", None)


def required_twice(blocks):
    """A course nobody can repeat, printed as a required row in two lists: both lists mean the same course."""
    seen = {}
    for b in blocks:
        if b.get("x") == "m":
            for i in b["items"]:
                for o in i["o"]:
                    alone = b["rule"]["t"] == "all" and len(i["o"]) == 1 and "and" not in o
                    for ids in [o["i"]] + o.get("and", []):
                        seen.setdefault(min(ids), []).append(alone)
    return [c for c, rows in seen.items() if len(rows) == 2 and all(rows) and CATALOG.get(c, {}).get("once")]


def own_option(node, name):
    """"Option 2 (Required for Actuarial Science Majors)": the other options are not open to this major."""
    if node["t"] != "g" or node["n"] != 1:
        return node
    for kid in node["g"]:
        m = re.search(r"\(required for (.+?) majors?\)", kid["h"] or "", re.I)
        if m and m.group(1).lower() in name.lower():
            return {**node, **kid, "h": " › ".join(x for x in (node["h"], kid["h"]) if x), "note": node.get("note") or ""}
    return node


# Headings with text instead of a table: "Electives: additional PSYCH courses"
DUTY = re.compile(r"^(?:[\w ]*\bstudents |[\w ]*\bmajors )?must\b|^(?:complete|select)\b|^at least \d|^additional [A-Z& ]+ courses|\bmust (?:complete|be fulfilled|create|take|participate)\b|^any course with\b|\bmajors must complete\b", re.I)
NO_DUTY = re.compile(r"residen|quality|gpa|honors|thesis|advis|\bnotes?\b|options?\b|free elective|electives for the degree|other college|develop|approval|select(?:ion|ing)\b|substitution|expectations|areas of concentration|career", re.I)
# Sentences on the whole major that no list shows
WHOLE = re.compile(r"\bone of (?:the|these)(?: following)? (?:major |named )?options\b|\bone named option\b|\bof those credits must be numbered\b|^\d\d credits from:$|^\d\d credits the major\b|^a minimum of \d\d credits in the major is required|^complete \d\d credits of [\w ]+ from these options", re.I)


def has_table(node):
    return any(kind in ("t", "d") or kind == "h" and has_table(x) for kind, x in node["body"])


def in_words(node, path=()):
    """[(heading, text)] of requirements the Guide only describes."""
    out = []
    for kind, x in node["body"]:
        if kind == "p":
            out += [(" › ".join(path) or "Whole major", s) for s in re.split(r"(?<=[.;])\s+", x) if WHOLE.search(s) and not re.search(r"^declare\b|\binstead of\b|\bmay\b|\bencouraged\b", s, re.I)]
        elif kind == "h" and has_table(x):
            out += in_words(x, (*path, x["title"]))
        elif kind == "h" and not NO_DUTY.search(x["title"]):
            text = " ".join(dict.fromkeys(t for k, t in x["body"] if k == "p"))
            if DUTY.search(text) or text and re.search(r"class requirement$", x["title"], re.I):
                out.append((" › ".join((*path, x["title"].strip(" :"))), text))
    return out


def requirements_part(html):
    """The title and the Requirements tab: a page is ten times larger than what we read."""
    h1 = re.findall(r"<h1[^>]*page-title.*?</h1>", html, re.S)
    tab = re.search(r'<div id="requirementstextcontainer".*?(?=<div id="[a-z]+textcontainer"|<footer)', html, re.S)
    return h1[0] + tab.group() if h1 and tab else html


def parse_program(html, path):
    soup = BeautifulSoup(requirements_part(html), "lxml")
    link_footnotes(soup)
    wrap_loose_text(soup)
    h1 = soup.find("h1", class_="page-title") or soup.find_all("h1")[-1:] and soup.find_all("h1")[-1]
    h2s = soup.find_all("h2", attrs={"name": "requirementstext"})
    if not h1 or not h2s:
        return None
    parts = path.strip("/").split("/")
    m = DEGREE_RE.search(path)
    prog = {"id": parts[-1], "name": clean(h1.get_text()), "college": parts[1].replace("-", " ").title(),
            "degree": m.group(1).upper() if m else "", "url": GUIDE + path, "blocks": []}
    tree, details = outline(soup, h2s), {}
    for top in tree:
        major = re.search(r"major|requirements for", top["title"], re.I) and not is_college(top["title"])
        for n in section(top, table_segments, details, top=True):
            n = own_option(n, prog["name"])
            n["path"] = n.get("path", [])[1:]
            b = to_block(n, "" if major else top["title"])
            if (b["rule"]["t"] != "info" or "req" in b) and not n.get("free"):
                b["x"] = "c" if is_college(top["title"]) else "m"      # one course counts once among blocks with the same x
            prog["blocks"].append(b)
            top_h = to_block({**n, "h": "", "t": "info", "items": []}, "" if major else top["title"])["h"]
            for text, h in [(x, b["h"]) for x in n.get("also", [])] + [(x, top_h) for x in n.get("rest", [])]:
                prog["blocks"].append({"h": ("" if h == "Requirements" and text in n.get("rest", []) else h + " › ") + re.split(r"(?<=[a-z0-9])\. ", text)[0], "rule": {"t": "info"}, "note": text, "items": []})
    for top in tree:
        for h, text in [] if is_college(top["title"]) else in_words(top):
            if not any(b["h"].startswith(h) and (b["note"] == text or h != "Whole major" and not b["items"]) for b in prog["blocks"]):
                prog["blocks"].append({"h": h, "rule": {"t": "info"}, "note": text, "items": []})
    for top in tree:
        shared(top, prog)
    for s in re.split(r"(?<=[.;])\s+", " ".join(clean(dd.get_text()) for dd in soup.select("dl.sc_footnotes dd"))):
        if BOTH.search(s) and not NEVER.search(s.split(", but ")[0]) and course_ids(s):
            prog["twice"] = list(dict.fromkeys(prog.get("twice", []) + course_ids(s)))
    same = required_twice(prog["blocks"])
    if same:
        prog["twice"] = list(dict.fromkeys(prog.get("twice", []) + same))
    opts = [o for b in prog["blocks"] for i in b["items"] for o in i["o"]]
    topics = {}
    for o in opts:
        if BOTH.search(o["t"]):
            prog["twice"] = list(dict.fromkeys(prog.get("twice", []) + o["i"] + [x for ids in o.get("and", []) for x in ids]))
        if aside(o["t"]):
            topics.setdefault(o["i"][0], set()).add(aside(o["t"]))
    for o in opts:      # one number under several topics: the number is no proof
        if len(topics.get(o["i"][0], ())) > 1 and o["t"].endswith(")"):
            o["chk"] = 1
    # "COMP SCI courses may only fulfill one COMP SCI major requirement area": kept for pages that do not know `x`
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


def read_catalog(html):
    """Guide course page -> {id: {"c": (low, high), "t": title}} for every cross-listed id."""
    out, text = {}, lambda h: clean(unescape(re.sub(r"<[^>]+>", "", h)))
    for block in html.split('<div class="courseblock')[1:]:
        m = re.search(r'class="courseblockcode">(.*?)</span>\s*\W*(.*?)</strong>', block, re.S)
        c = re.search(r'courseblockcredits[^>]*>(.*?)</p>', block, re.S)
        if m:
            rec = {"c": span(text(c.group(1))) if c else None, "t": text(m.group(2)).strip(" —–-")}
            if re.search(r"Repeatable for Credit:\s*No", text(block)):
                rec["once"] = True
            out.update({to_id(d): rec for d in designations(text(m.group(1)))})
    return out


def load_catalog(download=True):
    """Credits and titles of every course from the public Guide course pages, one request at a time."""
    if not CATALOG:
        have = [f for f in (os.listdir(CACHE) if os.path.isdir(CACHE) else []) if f.startswith("courses__")]
        paths = sorted(set(re.findall(r'href="(/courses/[a-z0-9_\-]+/)"', fetch("/courses/")))) if download else ["/" + f[:-5].replace("__", "/", 1) + "/" for f in have]
        for p in paths:
            new = not os.path.exists(os.path.join(CACHE, p.strip("/").replace("/", "__") + ".html"))
            CATALOG.update(read_catalog(fetch(p)))
            if new:
                time.sleep(2)
    return CATALOG


def fill_credits(programs):
    """Rows under "6 credits from:" often carry no hours; take them from the course pages."""
    for p in programs:
        for b in p["blocks"]:
            for o in (o for i in b["items"] for o in i["o"]):
                low = CATALOG.get(o["i"][0], {}).get("c")
                if o.get("c") and low and "and" not in o and span(o["c"]) and low[0] * 2 <= span(o["c"])[0] <= low[1] and (b["rule"]["t"] in ("all", "n") or "req" in b):
                    o["m"] = int(span(o["c"])[0])      # the Guide asks for 3 credits of a 1-4 credit course
                c = None if o.get("c") else opt_credits(o)
                if c:
                    o["c"] = f"{c[0]:g}" if c[0] == c[1] else f"{c[0]:g}-{c[1]:g}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--offline", action="store_true", help="course pages from the cache only")
    a = ap.parse_args()
    paths = [p for p in discover() if not a.only or p.strip("/").endswith(a.only)]
    print(len(paths), "program pages")
    with ThreadPoolExecutor(6) as ex:
        htmls = list(ex.map(fetch, paths))
    os.makedirs(OUT, exist_ok=True)
    load_catalog(not a.offline)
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
