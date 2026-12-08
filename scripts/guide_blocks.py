# -*- coding: utf-8 -*-
"""Turn the headings and course tables of a Guide requirements page into blocks the planner can count.

A node is one requirement:
    {"t": "all" | "n" | "cr", "n", "c", "items"}         one list of courses
    {"t": "g", "n": groups needed, "g": [nodes], "tn", "tc"}   several lists ("one course from each area", "Option A or B")
    {"t": "info", "why", "items"}                        listed, not counted
"why" is "norule" (no sentence says how many: a heading above may still settle it), "limit" (a condition we do not
model) or "rec" (recommended courses). Wrongly "done" is worse than uncounted, so every doubt ends in "info".
"""
import re

from guide_rules import OPTION, read, sentences, tidy

# id -> {"c": (low, high) credits, "t": official title}; filled from the Guide's course pages
CATALOG = {}
BENIGN = re.compile(r"^(?:h|d|s|honors?( econ)?|wes-cs|k-12|bim|required|(?:from|to|since|before|after|present|circa|century|centuries|bce|ce|ad|\d+(?:st|nd|rd|th)?|[-–,. ])+|.*\b(?:recommended|preferred|approved (?:for|lab)|offered in|only if pursuing|for those who|meets? (?:cals|lab)|also counts?|counts for|also satisfies|satisfies|component of|communications intensive|grade|encouraged to enroll|"
                    r"or test out|was me|advising|spring only|fall only|many separate topics|multiple separate topics|topics vary|complete one course|limited access|laboratory|german, nordic|in english|humanities|social sciences|required for|by consent|honors credit)\b.*)$", re.I)
RECOMMENDED = re.compile(r"^(?:highly |strongly )?(?:recommended|suggested|sample|examples?)\b|\b(?:recommended|suggested) (?:courses?|electives?)\b|\bcareer paths?\b", re.I)
SOFT = re.compile(r"\b(elective|option|additional|choice|breadth|depth|distribution|approved|categor|area|emphas|focus|track|recommended)", re.I)
CORE = re.compile(r"\b(core|required|foundation\w*|fundamental\w*|capstone|prerequisites?|requisites?|gateway)\b", re.I)
OPENROW = re.compile(r"^(?:or )?(?:any|all|other|most)\b.*\b(?:courses?|class(?:es)?|credits?)\b(?!.*\bfollowing\b)|^any\b|^ap or ib\b|^placement\b|^or higher\b|^test out\b|courses? numbered\b.*(?:above|higher|\d)\)?\.?$|^select from [A-Z]", re.I)
EITHER = re.compile(r"\bnot (?:\w+ ){0,3}both\b|\bcannot both\b|^only one\b|^consult (?:with )?your advisor", re.I)       # matters once several rows add up
CHOICE = re.compile(r"^(?:choose|select|pick)\b", re.I)       # a choice without a number
REMARK = re.compile(r"^(?:only one|an? course|courses?|students?)\b.*\b(?:may|can|cannot|must|will)\b", re.I)
STRICT = re.compile(r"^(?:option|path)\s*(?:[0-9]{1,2}|[a-h])\b", re.I)
ALTERNATIVES = re.compile(r"\b(emphas[ei]s|focus(?: areas?)?|tracks?|pathways?|concentrations?)\b", re.I)


def span(text):
    """'6-8' -> (6, 8); None when there is no number."""
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text or "")]
    return (n[0], n[-1]) if n else None


def part_credits(ids):
    return next((CATALOG[i]["c"] for i in ids if i in CATALOG and CATALOG[i].get("c")), None)


def opt_credits(o):
    """(low, high) credits of an option; None when the Guide never says."""
    if o.get("c"):
        return span(o["c"])
    got = [part_credits(ids) for ids in [o["i"]] + o.get("and", [])]
    return (sum(g[0] for g in got), sum(g[1] for g in got)) if all(got) else None


def size(items, default=3):
    """(low, high) credits when every row is taken; the cheapest alternative sets the low end."""
    lo = hi = 0
    for i in items:
        c = [opt_credits(o) or (default, default) for o in i["o"]]
        lo, hi = lo + min(x[0] for x in c), hi + max(x[1] for x in c)
    return lo, hi


def aside_of(title):
    m = re.search(r"\(([^()]*(?:\([^()]*\))?[^()]*)\)\s*$", title)
    return m.group(1).strip() if m else ""


def aside(title):
    """What a row adds in brackets: the topic, or a remark."""
    note = aside_of(title)
    return "" if BENIGN.match(note) else note


def conditional(opt):
    """A row that names one topic of a repeatable course ('Historical Studies (Sparta)') or a condition: having the course number is not proof."""
    if re.search(r"\b(?:enrollments?|taken)\b.*\b20(?:2[2-9]|3\d)\b", aside_of(opt["t"]), re.I):      # "approved for enrollments Fall 2026 and later"
        return True
    note = aside(opt["t"])
    if not note:
        return False
    if any(i in CATALOG and CATALOG[i].get("once") for i in opt["i"]) and not re.search(r"\b(?:only|if|when|unless|must|topics?|sections?|not|credits?)\b", note, re.I):
        return False
    official = next((CATALOG[i]["t"] for i in opt["i"] if i in CATALOG), None)
    flat = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    return not (official and flat(official) == flat(opt["t"]))


# ── Tables ────────────────────────────────────────────────────────────────

def table_rows(tbl, course_row, credits_of, clean, notes):
    """Rows of a course list as plain dicts."""
    for tr in tbl.find_all("tr"):
        cls = tr.get("class") or []
        hours = credits_of(tr.find("td", class_="hourscol"))
        if "listsum" in cls:
            yield {"k": "sum", "hrs": span(hours)}
            continue
        if "hidden" in cls or "sctablehead" in cls:
            continue
        cm = tr.find("span", class_="courselistcomment")
        if cm or "areaheader" in cls or "areasubheader" in cls:
            txt = clean((cm or tr.find("td") or tr).get_text())
            lvl = 1 if "areaheader" in cls else 2 if "areasubheader" in cls else 3
            if txt:
                yield {"k": "head", "lvl": lvl, "ind": bool(tr.find(class_=re.compile("blockindent"))), "text": txt, "hrs": span(hours), "foot": notes(tr)}
            continue
        code = tr.find("td", class_="codecol")
        if not code:
            continue
        opt = course_row(tr, code)
        if opt:
            if conditional(opt) or any(re.search(r"^only (?:certain|\d)|^excluding|^may not include|^(?:a )?maximum\b|^no more than|^up to\b|^at most", f, re.I) for f in notes(tr)):
                opt["chk"] = 1
            if any(EITHER.search(f) and not re.search(r"\beither\b", f, re.I) for f in notes(tr)):
                opt["lim"] = 1
            yield {"k": "row", "opt": opt, "or": "orclass" in cls}
        else:
            td = code.find_next_sibling("td")
            txt = clean(code.get_text() + " " + (td.get_text() if td else ""))
            if txt:
                yield {"k": "head", "lvl": 3, "ind": True, "text": txt, "hrs": span(hours), "foot": [], "raw": bool(re.match(r"[A-Z][A-Z &]* \d+\b", txt))}


def segments(rows):
    """Runs of headers followed by course rows."""
    segs, total, cur = [], None, {"heads": [], "items": [], "open": []}
    for r in rows:
        if r["k"] == "sum":
            total = r["hrs"]
        elif r["k"] == "head":
            rd = read(r["text"])
            subject = re.match(r"all (?!of\b|the\b|following\b|required\b|courses\b|these\b|\d)[\w&, -]+ courses$", tidy(r["text"]).strip(" :."), re.I)      # "All Art History courses"
            if not r["hrs"] and (r.get("raw") or subject or OPENROW.search(tidy(r["text"])) and not rd["k"]):
                cur["open"].append(r["text"])
                continue
            last = cur["heads"][-1] if cur["heads"] else None
            stale = last and (r["lvl"] == 1 or (r["lvl"] == 2 and any(h["lvl"] == 2 for h in cur["heads"]) and last["r"]["k"] != "g" and not last["r"].get("opt"))
                              or (r["lvl"] == 2 and last["lvl"] == 3 and last["hrs"] and not last["r"]["k"] and last["r"]["ok"] and not last["opt"])
                              or (r["lvl"] == 3 and last["lvl"] == 3 and r["hrs"] and last["hrs"]))      # a header without courses of its own
            if cur["items"] or cur["open"] or stale:
                segs.append(cur)
                cur = {"heads": [], "items": [], "open": []}
            for f in r["foot"]:     # a footnote on a header is part of its rule
                fr = read(f)
                if not fr["ok"] or fr["k"]:
                    rd = {**rd, "ok": False}
            cur["heads"].append({**r, "r": rd, "opt": bool(OPTION.search(tidy(r["text"])))})
        elif r["or"] and cur["items"]:
            cur["items"][-1]["o"].append(r["opt"])
        elif r["opt"].get("c") and cur["items"] and any(h["hrs"] for h in cur["heads"]) and not any(o.get("c") for i in cur["items"] for o in i["o"]):
            segs.append(cur)        # the header's credits cover the rows above; this one is required by itself
            cur = {"heads": [], "items": [{"o": [r["opt"]]}], "open": []}
        else:
            cur["items"].append({"o": [r["opt"]]})
    segs.append(cur)
    return [s for s in segs if s["items"] or s["heads"]], total


def leaf(items, r, title="", open_=False, hrs=None, note=""):
    """Node for one list under a reading."""
    node = {"t": "info", "why": "norule", "items": items, "h": title, "open": open_, "hrs": hrs, "note": note}
    own = any(o.get("c") for i in items for o in i["o"])
    if RECOMMENDED.search(title) or RECOMMENDED.search(note[:60]) and not r["k"]:
        return {**node, "why": "rec"}
    if not r["ok"]:
        return {**node, "why": "limit"}
    k, n, c = r["k"], r.get("n"), r.get("c")
    if r.get("weak") and own:      # the title "Required Courses" over rows with their own credits
        return node
    if k == "g":
        return {**node, "why": "limit"}
    if not k and r.get("vague"):        # "Choose from the following courses: 6"
        if len(items) == 1 and len(items[0]["o"]) > 1 and not open_:
            k = "all"
        elif hrs and hrs[0] and hrs[0] == hrs[1] and not own:
            k, c = "cr", hrs[0]
        else:
            return {**node, "why": "limit"}
    if not k:
        if not hrs or own or not hrs[0]:
            return node
        lo, hi = size(items)
        singles = [opt_credits(o) for i in items for o in i["o"]]
        if len(items) == 1 or (not open_ and lo <= hrs[1] and hi >= hrs[0] and lo >= hrs[0]):
            k = "all"
        elif hrs[0] == hrs[1]:
            k, c = "cr", hrs[0]
        elif hrs[0] <= 6 and all(x and x[1] >= hrs[0] and x[0] <= hrs[1] for x in singles):   # "Statistics: 3-4" over 3- and 4-credit courses
            k, n = "n", 1
        else:
            return node
    if k == "all":
        if open_ or size(items, 1)[0] > 60:
            return {**node, "why": "limit"}
        if hrs and not own and size(items, 1)[0] > hrs[1]:      # more than the header's credits: a choice
            return {**node, "why": "limit"}
        return {**node, "t": "all"}
    if r.get("ec"):
        for i in items:
            for o in i["o"]:
                if not opt_credits(o) or opt_credits(o)[0] < r["ec"]:
                    o["chk"] = 1
    if k == "n":
        if n > len(items) and not open_ and all(len(i["o"]) == 1 for i in items) and sum(1 + len(i["o"][0].get("and", [])) for i in items) == n:
            return {**node, "t": "all"}
        if n > len(items) or (n == len(items) and open_ and n > 1):
            return {**node, "why": "limit"}
        if hrs and not c and not own and sum(sorted((max((opt_credits(o) or (9, 9))[1] for o in i["o"]) for i in items), reverse=True)[:n]) < hrs[0]:
            return {**node, "why": "limit"}
        c = c or asked(items, n, hrs)
        return {**node, "t": "n", "n": n, **({"c": c} if c and not enough(items, n, c) else {})}
    if not open_ and size(items, 9)[1] < c:
        return {**node, "why": "limit"}
    return {**node, "t": "cr", "c": int(c) if c == int(c) else c}


def asked(items, n, hrs):
    """Credits behind "three courses: 9": a course taken for 1 of its 1-6 credits is not enough. A little short is fine when the listed courses never carry more."""
    if not hrs or any(o.get("c") for i in items for o in i["o"]):
        return None
    known = [opt_credits(o) or (hrs[0] / n,) * 2 for i in items for o in i["o"]]
    least = lambda k: sum(sorted(x[k] for x in known)[:n])  # noqa: E731
    c = min(hrs[0], least(1))
    if 3 * c <= 2 * hrs[0]:      # two small courses for half the credits
        c = hrs[0] - 1
    return None if least(0) >= c else int(c) if c == int(c) else c


def enough(items, n, c):
    """Any n courses of the list already carry c credits."""
    lows = sorted((opt_credits(o) or (0, 0))[0] for i in items for o in i["o"])
    return sum(lows[:n]) >= c


def flat(nodes):
    return [i for n in nodes for i in (flat(n["g"]) if n["t"] == "g" else n["items"])]


def counted(node):
    return node["t"] != "info"


def drop(node, why="limit"):
    """Stop counting a node; recommended lists stay recommended."""
    if node["t"] == "g":
        node["items"] = flat([node])
        node.pop("g")
    node.update(t="info", why="rec" if node.get("why") == "rec" else why)


def unguess(nodes):
    """A short list taken as required for want of a rule gives way to a stated rule."""
    for n in nodes:
        if n.pop("lone", False):
            n.update(t="info", why="norule")


def group(r, kids, title="", hrs=None, note=""):
    """One node for a rule over several lists. kids: [(title, nodes)]. None when a part is not understood."""
    kids = [(t, ns) for t, ns in kids if ns]
    if len(kids) < 2 or not r["ok"] or any(n.get("also") or n.get("rest") for _, ns in kids for n in ns):      # part of a group is only described in words
        return None
    out = []
    if r.get("first"):      # "two courses, at least one from X": X and the rest of the pool
        word = lambda s: re.sub(r"[^a-z]", "", s.lower())  # noqa: E731
        (a, xs), (b, ys) = kids[0], kids[-1]
        if len(kids) != 2 or len(xs) != 1 or len(ys) != 1 or not word(a).startswith(word(r["first"])) or r["each"].get("n", 1) != 1:
            return None
        one = leaf(xs[0]["items"], {"ok": True, "k": "n" if r["each"].get("n") else "cr", **r["each"]}, a, xs[0].get("open"))
        if not counted(one) or any(n.get("open") for n in xs + ys):
            return None
        return {"t": "g", "n": 2, "g": [one, {**ys[0], "t": "n", "n": 0, "h": b}], "h": title, "note": note, **{k: r[k] for k in ("tn", "tc") if r.get(k)}}
    if r["k"] == "g":
        each = r.get("each")
        for t, ns in kids:
            if re.match(r"optionally, 1 of\b", t, re.I) and r.get("tn") == len(kids) and not r.get("pick") and len(ns) == 1 and (t, ns) == kids[-1]:
                out.append({**ns[0], "t": "n", "n": 0, "h": "Optional"})
                continue
            if all(not counted(n) and n["why"] == "norule" for n in ns):
                one = leaf(flat(ns), {"ok": True, "k": "n" if each.get("n") else "cr", **each}, t, any(n.get("open") for n in ns))
            elif len(ns) == 1 and ns[0]["t"] in ("n", "cr") and (ns[0].get("n") or 0) >= (each.get("n") or 0) and (ns[0].get("c") or 0) >= (each.get("c") or 0 if not each.get("n") else 0):
                one = ns[0]
            else:
                return None
            if not counted(one):
                return None
            out.append({**one, "h": t})
        pick = r.get("pick") or len(out)
        if hrs and not r.get("tn") and not r.get("tc") and all(o["t"] == "n" and o["n"] == 1 for o in out) and sum(sorted(min((opt_credits(x) or (0, 0))[0] for i in o["items"] for x in i["o"]) for o in out)[:pick]) < hrs[0]:
            r = {**r, "tc": hrs[0]}      # "one course from each area: 18 credits"
        if pick > len(out) or (r.get("exact") and pick != len(out)):
            return None
        return {"t": "g", "n": pick, "g": out, "h": title, "note": note, **{k: r[k] for k in ("tn", "tc") if r.get(k)}}
    if r["k"] == "n" and r.get("n") == 1:         # Option A / Option B
        for t, ns in kids:
            done = []
            for n in ns:
                if counted(n):
                    done.append(n)
                    continue
                lo, _ = size(n["items"], 1)
                if n["why"] != "norule" or n.get("open") or len(n["items"]) > 8 or (hrs and lo > 1.5 * hrs[1]) or re.search("elective", n["h"] or "", re.I):
                    return None
                done.append({**n, "t": "all"})
            if len(done) == 1 and done[0]["t"] == "all" and hrs and size(done[0]["items"])[0] < hrs[0] <= size(done[0]["items"])[1]:
                done[0] = {**done[0], "c": int(hrs[0])}      # a 1-3 credit course inside "3-6 credits"
            elif len(done) == 1 and done[0]["t"] == "all" and hrs and 3 * size(done[0]["items"])[1] <= 2 * hrs[0]:
                done[0] = {**done[0], "c": int(hrs[0])}      # 5 credits inside "9-10 credits"
            out.append({**done[0], "h": t} if len(done) == 1 else {"t": "g", "n": len(done), "g": done, "h": t})
        return {"t": "g", "n": 1, "g": out, "h": title, "note": note}
    return None


def pool(r, nodes, title, note=""):
    """A count over all the lists together: 'at least 12 credits from the following courses'."""
    if r["k"] not in ("n", "cr") or r.get("opt") or not nodes or any(counted(n) or n["why"] != "norule" for n in nodes):
        return None
    got = leaf(flat(nodes), r, title, any(n.get("open") for n in nodes), None, note)
    return got if counted(got) else None


def heads_of(seg):
    """Title, reading, hours and note of a run of headers."""
    title, r, hrs, note, ok, vague = [], {"k": None, "ok": True}, None, [], True, []
    for h in seg["heads"]:
        x = h["r"]
        ok = ok and x["ok"]
        if x["k"] and not (x.get("weak") and r["k"]):
            if r["k"] and not r.get("weak") and not (r.get("opt") and h["opt"]):
                ok = ok and {k: v for k, v in r.items() if k in ("k", "n", "c")} == {k: v for k, v in x.items() if k in ("k", "n", "c")}
            r = x
            if x.get("label"):
                title.append(x["label"])
            elif x.get("weak") or (len(h["text"]) < 50 and re.match(r"(?:one|two|three|four|five) (?!of\b|courses?\b|credits?\b|additional\b|options?\b)", h["text"], re.I)):      # "Two Core ECON Courses"
                title.append(h["text"])
            if len(h["text"]) > 28:
                note.append(h["text"])
        elif CHOICE.search(h["text"]) and not x["k"]:
            vague.append(h["text"])
            note.append(h["text"])
        elif len(h["text"]) <= 90 and x["ok"] and not REMARK.search(h["text"]):
            title.append(h["text"])
        else:
            note.append(h["text"])
        hrs = h["hrs"] or hrs
    if vague and not r["k"]:
        ok = ok and len(vague) == 1 and bool(re.search(r"\b(?:from|following|below)\b", vague[0], re.I))
        r = {**r, "vague": True}
    return " › ".join(t.strip(" :") for t in title), {**r, "ok": ok}, hrs, " ".join(note + seg["open"])


def spread(segs):
    """'Complete three courses' over lists that ask for one and two, or '10 credits' over two lists: the lists keep their own rules."""
    own = any(o.get("c") for s in segs for i in s["items"] for o in i["o"])
    for i, s in enumerate(segs):
        if len(s["heads"]) != 2 or s["heads"][0]["lvl"] != 1 or s["heads"][1]["lvl"] != 2 or s["heads"][0]["opt"]:
            continue
        top, kids = s["heads"][0], [s]
        for x in segs[i + 1:]:
            if not x["heads"] or x["heads"][0]["lvl"] == 1:
                break
            kids.append(x)
        subs = [k["heads"][-1] for k in kids]
        if len(kids) < 2 or not all(k["items"] and h["lvl"] == 2 and h["r"]["k"] == "n" and h["r"]["ok"] for k, h in zip(kids, subs)) or any(len(k["heads"]) > 1 for k in kids[1:]):
            continue
        if top["r"]["k"] == "n" and top["r"]["ok"] and top["r"]["n"] == sum(h["r"]["n"] for h in subs):
            s["heads"][0] = top = {**top, "r": {"k": None, "ok": True}, "text": re.sub(r"\s*\([^()]*\):?$", "", top["text"])}
        if top["hrs"] and not top["r"]["k"] and not own and not any(h["hrs"] for h in subs):
            s["heads"][0] = {**top, "hrs": None}


def low_credits(segs):
    """Least credits the printed numbers of a table add up to."""
    out = 0
    for s in segs:
        hrs = [h["hrs"][0] for h in s["heads"] if h["hrs"]]
        if hrs or any(o.get("c") for i in s["items"] for o in i["o"]):
            out += sum(hrs) or size(s["items"])[0]
    return out


def table_nodes(segs, total):
    """Nodes of one table. Group rules inside the table are resolved here."""
    out, area, bad, i = [], "", False, 0
    spread(segs)
    owner, wait = None, []      # the list named after the whole area, and text-only requirements of that area
    words = []                  # text-only areas: "ANTHRO electives: 15"
    while i < len(segs):
        s = segs[i]
        first = s["heads"][0] if s["heads"] else None
        if first and first["lvl"] == 1:
            area, bad = "" if first["r"]["k"] or STRICT.search(first["text"]) else first["text"].strip(" :"), not first["r"]["ok"]
        if first and first["lvl"] < 3:
            owner, wait = None, []
        # a header that rules over the lists after it
        g = next((k for k, h in enumerate(s["heads"]) if h["r"]["k"] == "g" or (h["r"]["k"] == "n" and h["r"].get("n") == 1 and not h["opt"]
                  and ((k + 1 < len(s["heads"]) and s["heads"][k + 1]["opt"]) or (not s["items"] and k + 1 == len(s["heads"]) and i + 1 < len(segs) and segs[i + 1]["heads"] and segs[i + 1]["heads"][0]["opt"])))), None)
        if g is None and first and i + 1 < len(segs) and segs[i + 1]["heads"] and STRICT.search(first["text"]) and STRICT.search(segs[i + 1]["heads"][0]["text"]):
            s = {**s, "heads": [{"lvl": first["lvl"], "r": {"k": "n", "n": 1, "ok": True, "opt": True}, "text": "", "hrs": None, "ind": False, "opt": False}] + s["heads"]}
            g = 0
        if g is not None:
            p = s["heads"][g]
            kids, j = [], i
            lead, pr, phrs, pnote = heads_of({"heads": s["heads"][:g + 1], "open": []})
            rest = {**s, "heads": s["heads"][g + 1:]}
            queue = [rest] if rest["items"] or rest["heads"] else []
            kid = (rest["heads"] or (segs[i + 1]["heads"] if not queue and i + 1 < len(segs) else []) or [p])[0]["lvl"]      # level of the group headers
            optkind = p["r"]["k"] == "n"
            while True:
                j += 1
                if j >= len(segs) or not segs[j]["heads"]:
                    break
                h = segs[j]["heads"][0]
                if h["opt"] and optkind and h["lvl"] >= kid:
                    pass
                elif h["lvl"] < kid or (h["lvl"] <= p["lvl"] and kid < p["lvl"] and h["lvl"] < kid) or (phrs and h["hrs"]):
                    break
                elif kid == p["lvl"] and h["lvl"] == kid and (optkind and not h["ind"] and not re.match(r"and\b", h["text"], re.I) or not optkind and p["lvl"] == 1):
                    break
                elif optkind and h["lvl"] <= kid and not h["ind"] and not re.match(r"and\b", h["text"], re.I):
                    break
                queue.append(segs[j])
            for q in queue:
                t, r, hrs, note = heads_of({**q, "heads": [x for x in q["heads"] if not (optkind and x["opt"] and not x["r"]["k"])]})
                new = not kids or (q["heads"] and (q["heads"][0]["opt"] if optkind else True))
                label = q["heads"][0]["text"].strip(" :") if new and q["heads"] else t
                r = {**r, "ok": (r["ok"] or label.lower().startswith("optionally, 1 of")) and not any(x["opt"] and not x["r"]["ok"] for x in q["heads"])}
                node = [leaf(q["items"], r, "" if label == t else t, bool(q["open"]), hrs, note)] if q["items"] else []
                if new:
                    kids.append((label, node))
                else:
                    kids[-1][1].extend(node)
            title = " › ".join(dict.fromkeys(x for x in (area, lead) if x))
            if len(kids) == 1 and p["r"]["k"] == "g" and pr["ok"] and not bad and p["r"].get("each") == {"n": 1} and not p["r"].get("pick") and len(kids[0][1]) == 1 and all(len(x["o"]) > 1 for x in kids[0][1][0]["items"]):
                out.append({**kids[0][1][0], "t": "all", "h": title, "note": pnote})       # "one course from each group" over "A or B" rows
                i = j
                continue
            whole = None if bad or any(not ns for _, ns in kids) else group({**p["r"], "ok": pr["ok"]}, kids, title, phrs, pnote)
            if whole:
                out.append(whole)
            else:
                for t, ns in kids:
                    for n in ns:
                        out.append({**n, "t": "info", "why": "limit", "h": " › ".join(x for x in (title, t) if x), "note": (pnote or p["text"]) + (" " + n["note"] if n.get("note") else "")})
            i = j
            continue
        i += 1
        if not s["items"]:
            if out and out[-1].get("area") == area != "" and len(s["heads"]) == 1 and first["lvl"] == 3 and first["hrs"]:      # "Another PL PATH course: 3" after the required rows
                out[-1].setdefault("also", []).append(first["text"])
            elif first and first["lvl"] == 3:
                texts = [h["text"] for h in s["heads"] if h["lvl"] == 3 and (h["hrs"] or h["r"]["k"]) and not h.get("raw") and not re.search(r"\b(?:see|below)\b|:$|following\W*$", h["text"], re.I)]
                (owner.setdefault("also", []) if owner else wait).extend(texts)
            elif first and any(h["hrs"] for h in s["heads"]) and s["open"]:      # "Select one of the following: 3" over open rows
                words.append(" › ".join(h["text"].strip(" :") for h in s["heads"]))
            elif first and any(h["hrs"] for h in s["heads"]) and not any(re.search(r"\b(?:see|below|total credits)\b|:$|following\W*$", h["text"], re.I) for h in s["heads"][1:] or [first]):
                words.append(" › ".join(h["text"].strip(" :") for h in s["heads"]))
            continue
        t, r, hrs, note = heads_of(s)
        if first and first["text"].strip(" :").lower() == "or":       # either the list above or this one
            r = {**r, "ok": False}
            if out:
                drop(out[-1])
        if bad:
            r = {**r, "ok": False}
        t = " › ".join(dict.fromkeys(x for x in ([] if t.startswith(area) else [area]) + [t] if x))
        out.append({**leaf(s["items"], r, t, bool(s["open"]), hrs, note), "headed": bool(s["heads"]), "area": area})
        if not owner and not any(h["lvl"] == 3 and not h["r"]["k"] and not CHOICE.search(h["text"]) for h in s["heads"]):
            owner = out[-1]
            if wait:
                owner["also"], wait = wait, []
    if out and words:
        out[-1]["rest"] = words
    if total and low_credits(segs) < total[0]:      # "3-6 credits" twice in a total that needs 9 of them
        for n in out:
            if n["t"] == "cr" and n.get("hrs") and n["hrs"][0] < n["hrs"][1]:
                drop(n)
    for n in out:
        n["total"] = total
    return out


def settle_rows(nodes, total, heading, rule_ok=True):
    """Rows that carry their own credits are all required while they add up to the table's total."""
    open_ = [n for n in nodes if n["t"] == "info" and n["why"] == "norule" and any(o.get("c") for i in n["items"] for o in i["o"]) and not n.get("open")]
    low = lambda n: size(n["items"])[0]  # noqa: E731
    if total:
        rest = sum(n["hrs"][0] if n.get("hrs") else (n.get("c") if n["t"] == "cr" else 0) or 0 for n in nodes if n not in open_)
        for n in sorted(open_, key=low):
            n["fits"] = True
        left = sorted(open_, key=low)
        while left and sum(map(low, left)) + (rest if rest <= total[1] else 0) > total[1]:
            left.pop()["fits"] = False
        for n in open_:
            if n.pop("fits") and not RECOMMENDED.search(heading):
                n["t"] = "all"
        return
    headed = [n for n in nodes if n["h"]]
    for n in open_:
        name = (n["h"] or heading).split(" › ")[-1]
        few = len(n["items"])
        strong = CORE.search(name) and not SOFT.search(name)
        if few <= (6 if strong else 4 if not SOFT.search(name) else 0) and (strong or len(headed) < 2):
            n["t"], n["lone"] = "all", not strong


# ── Headings ──────────────────────────────────────────────────────────────

def same_name(a, b):
    f = lambda s: re.sub(r"(courses?|requirements?|cals|s\b|[^a-z])", "", s.lower())  # noqa: E731
    return f(a) and f(a) == f(b)


def references(segs, details):
    """'Major Electives: complete 15 credits (see list below)': the rule of a list printed under its own heading."""
    area = ""
    for s in segs:
        for h in s["heads"]:
            area = h["text"].strip(" :") if h["lvl"] == 1 else area
        if s["heads"] and not s["items"]:
            rules = [h for h in s["heads"] if h["r"]["k"] and not h["r"].get("weak")]
            if len(rules) == 1 and area and re.search(r"\b(?:below|lists?)\b", rules[0]["text"], re.I):
                details[area] = rules[0]["text"]


def section(node, parse, details=None, top=False):
    """Nodes under one heading. node: {"title", "body": [("p", text) | ("t", table) | ("h", node) | ("d", {name: detail})]}"""
    details = {} if details is None else details
    texts, after, caps = [node["title"]], [], []
    for kind, x in node["body"]:
        if kind == "d":
            details.update(x)
    named = next((v for k, v in details.items() if same_name(k, node["title"]) and re.search(r"\b(?:lists?|below|following)\b", v)), None)
    if named and re.match(r"\d+ credits?\b", named):
        named = "Complete " + named
    seen = False
    for kind, x in node["body"]:
        if kind == "p":
            (after if seen else texts).append(x)
        elif kind in ("t", "h"):
            seen = True
    r = read("\n".join(([named] if named else []) + texts[1:]))
    head = read(node["title"])
    if not r["k"] and head["k"]:
        r = {**head, "ok": r["ok"] and head["ok"]}
    if any(re.search(r"\b(at least|no more than|maximum|up to|only)\b", a, re.I) and not read(a)["ok"] for a in after):
        r = {**r, "ok": False}
    if top and not r["ok"] and (sum(kind in ("t", "h") for kind, _ in node["body"]) > 1 or not re.search(r"following|list below|these courses", " ".join(t for t in texts[1:] if not read(t)["ok"]), re.I)):     # general remarks on the whole major
        r = {"k": None, "ok": True}
    intro = " ".join(texts[1:])
    again = bool(re.match(r"of the (?:\d+|nine|ten) (?:credits|courses|required)\b", intro, re.I))       # the same courses, looked at again
    if top and any(re.search(r"\b(?:only one|no more than|at most|maximum)\b.*\b(?:counts?|apply|used)\b", s, re.I) and not read(s)["ok"] for t in texts[1:] for s in sentences(tidy(t))):
        caps.append(1)
    intro = intro if 20 < len(intro) < 420 else ""
    entries = []
    for kind, x in node["body"]:
        if kind == "t":
            segs, total = parse(x)
            references(segs, details)
            entries.append(("t", "", table_nodes(segs, total), total))
        elif kind == "h":
            entries.append(("h", x["title"], section(x, parse, details), None))
    entries = [e for e in entries if e[2]]
    if RECOMMENDED.search(node["title"]):
        r = {"k": None, "ok": True}
        for e in entries:
            for n in e[2]:
                drop(n, "rec")
    every = [n for e in entries for n in e[2]]
    whole = None
    if r["ok"] and r["k"] and r["k"] != "all":
        unguess(every)
    if every and r["ok"] and r["k"]:
        if r["k"] == "g" or (r["k"] == "n" and r.get("n") == 1 and (r.get("opt") or any(OPTION.search(tidy(e[1] or (e[2][0]["h"] or ""))) for e in entries))):
            if len(entries) == 1 and entries[0][0] == "t":      # the table's headers are the groups
                parts = {}
                for n in every:
                    parts.setdefault((n["h"] or "").split(" › ")[0], []).append({**n, "h": (n["h"] or "").partition(" › ")[2]})
                whole = group(r, list(parts.items()), "", None, intro) if "" not in parts else None
            elif len(entries) > 1:
                whole = group(r, [(e[1] or (e[2][0]["h"] or "").split(" › ")[0], e[2]) for e in entries], "", None, intro)
            if not whole and r["k"] == "n" and len(every) == 1 and every[0]["t"] == "info" and every[0]["why"] == "norule":
                whole = leaf(every[0]["items"], r, every[0]["h"], every[0].get("open"), None, intro)
                whole = whole if counted(whole) else None
            if not whole and (r["k"] == "n" or r.get("pick")) and len(every) > 1:     # only some of these lists are needed
                for n in every:
                    drop(n)
        elif r["k"] == "all":
            for n in every:
                if n["t"] == "info" and n["why"] == "norule" and not r.get("weak") and (len(every) == 1 or not n["h"]):
                    n.update({k: v for k, v in leaf(n["items"], r, n["h"], n.get("open"), n.get("hrs"), n.get("note", "")).items() if k in ("t", "why")})
        else:
            whole = pool(r, every, "", intro)
            if not whole and any(counted(n) for n in every):
                if not all(counted(n) for n in every):     # a count over ruled and unruled lists
                    for n in every:
                        if not counted(n):
                            n["why"] = "limit"
            elif not whole:
                for n in every:
                    n["why"] = "limit" if n["why"] == "norule" else n["why"]
    elif every and not r["ok"]:
        for e in entries:
            for n in e[2]:
                if e[0] == "t" or not counted(n):
                    drop(n)
    if top and any(re.search(r"^a maximum of \w+ courses\b.*\boverall\b", t, re.I) for t in texts[1:]):
        for n in every:
            if n["t"] == "g":
                drop(n)
    if caps:        # "only one course in translation counts": long credit lists need a look
        for n in every:
            if n["t"] == "cr" and len(n["items"]) > 10 or n["t"] == "g" and n.get("tc"):
                drop(n)
    if whole:
        whole["path"], whole["intro"], whole["free"] = [node["title"]], intro, r.get("free") or again
        return [whole]
    for e in entries:
        if e[0] == "t":
            settle_rows(e[2], e[3], node["title"])
            for n in e[2]:
                n["intro"] = n.get("intro") or (intro if n is e[2][0] else "")
    # Side-by-side lists without totals are areas to choose from; side-by-side tracks are alternatives
    heads = [e for e in entries if e[0] == "h"]
    if len(heads) > 1:
        choice = SOFT.search(node["title"]) or any(n.get("lone") and len(n["items"]) > 1 for e in heads for n in e[2])
        for e in heads:
            for n in e[2]:
                if n.pop("lone", False) and choice:
                    drop(n, "norule")
        alt = [e for e in heads if OPTION.search(tidy(e[1])) or ALTERNATIVES.search(e[1]) or ALTERNATIVES.search(node["title"])]
        if len(alt) > 1:
            whole = group({"k": "n", "n": 1, "ok": True}, [(e[1], e[2]) for e in alt], "", None, intro) if all(counted(n) for e in alt for n in e[2]) else None
            keep = [n for e in entries if e not in alt for n in e[2]]
            if whole:
                every = keep + [{**whole, "intro": intro}]
            else:
                for e in alt:
                    for n in e[2]:
                        drop(n)
    for n in every:
        n["path"] = [node["title"]] + n.get("path", [])
        n["free"] = n.get("free") or again
    return every


# ── Output ────────────────────────────────────────────────────────────────

def limited(node):
    """Rows that exclude each other are left to the student when the list adds rows up."""
    for x in node.get("g", []):
        limited(x)
    for o in (o for i in node.get("items", []) for o in i["o"]):
        if o.pop("lim", None) and (node["t"] == "cr" or node["t"] == "n" and node.get("n") != 1):
            o["chk"] = 1


def pack(node, items):
    """Requirement tree with item ranges into the block's flat list."""
    if node["t"] == "g":
        out = {"t": "g", "n": node["n"], "g": [pack(x, items) for x in node["g"]]}
        out.update({k: int(node[k]) for k in ("tn", "tc") if node.get(k)})
    else:
        out = {"t": node["t"], "k": [len(items), len(items) + len(node["items"])]}
        out.update({k: node[k] for k in ("n", "c") if (node.get(k) or node.get(k) == 0) and (node["t"] != "all" or k == "c")})
        items += node["items"]
    if node.get("h"):
        out["h"] = node["h"].split(" › ")[-1].strip(" :")
    return out


def to_block(node, prefix):
    limited(node)
    names = [x.strip(" :") for x in [prefix] + node.get("path", []) + (node["h"] or "").split(" › ") if x and x.strip(" :")]
    names = [x for i, x in enumerate(names) if i == 0 or x != names[i - 1]]
    note = node.get("note") or ""
    if node.get("intro") and node["intro"] not in note:
        note = (node["intro"] + " " + note).strip()
    block = {"h": " › ".join(names) or "Requirements", "rule": {"t": "info"}, "note": note, "items": []}
    if node["t"] == "g":
        block["req"] = pack(node, block["items"])      # older pages read `rule` and list the courses uncounted
        block["req"].pop("h", None)
    else:
        block["items"] = node["items"]
        block["rule"] = {"t": node["t"], **({k: node[k] for k in ("n", "c") if node.get(k) and node["t"] not in ("all", "info")})}
    return block
