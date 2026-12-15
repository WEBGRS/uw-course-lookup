# -*- coding: utf-8 -*-
"""UW-Madison Office of the Registrar course grade-distribution reports (official source).

The registrar publishes one PDF per fall/spring term (https://registrar.wisc.edu/grade-reports/).
Each row is a course section: # grades, average GPA and the percentage of each grade.
Sections of five or fewer students are redacted ("***"), but the course total still counts them.

    python scripts/registrar.py            # download any missing report and parse it
    python scripts/registrar.py --check    # compare parsed course totals with the database
"""
import json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(os.path.dirname(HERE), "data", "registrar")
PAGE = "https://registrar.wisc.edu/grade-reports/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
GRADES = ["a", "ab", "b", "bc", "c", "d", "f", "s", "u", "cr", "n", "p", "i", "nw", "nr", "other"]
HEAD = ["A", "AB", "B", "BC", "C", "D", "F", "S", "U", "CR", "N", "P", "I", "NW", "NR", "Other"]
POINTS = {"a": 4, "ab": 3.5, "b": 3, "bc": 2.5, "c": 2, "d": 1, "f": 0}
PARSER_VERSION = 4


def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120).read()


def report_links():
    """{term: box url} for the course grade-distribution table on the registrar page."""
    html = _get(PAGE).decode("utf-8", "replace")
    i = html.find("Course Grade-Distribution")
    out = {}
    for row in re.findall(r"<tr>(.*?)</tr>", html[i:], re.S):
        y = re.search(r"(\d{4})\s*(?:&#8211;|–|-)\s*(\d{4})", row)
        links = re.findall(r'href="(https://uwmadison(?:\.app)?\.box\.com/s/[0-9a-z]+)"', row)
        if not y or len(links) != 2:
            continue
        yy = y.group(2)[2:]
        out[int(f"1{yy}2")], out[int(f"1{yy}4")] = links
    return out


def download(term, url):
    path = os.path.join(DIR, f"dist-{term}.pdf")
    if not os.path.exists(path):
        data = _get("https://uwmadison.box.com/shared/static/" + url.rsplit("/", 1)[1])
        if not data.startswith(b"%PDF"):
            raise RuntimeError(f"{term}: not a PDF from {url}")
        open(path + ".part", "wb").write(data)
        os.replace(path + ".part", path)
    return path


def _num(t):
    return 0.0 if t == "." else float(t)


def _rows(page):
    """Words grouped into visual rows (values are sometimes printed 1px above their label)."""
    import fitz
    m = page.rotation_matrix  # older reports are landscape pages stored rotated 90 degrees
    words = []
    for w in page.get_text("words"):
        r = fitz.Rect(w[:4]) * m
        words.append((r.x0, r.y0, r.x1, r.y1, w[4]))
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows, cur, y = [], [], None
    for w in words:
        c = (w[1] + w[3]) / 2
        if y is not None and c - y > 3:
            rows.append(cur); cur = []
        if not cur:
            y = c
        cur.append(w)
    if cur:
        rows.append(cur)
    return rows


def parse(path):
    """{"term": int, "courses": {"SUBJ NUM": {"n", "gpa", "pct", "sections": {sec: {...} | None}}}}."""
    import fitz
    doc = fitz.open(path)
    term, courses, cols = None, {}, None
    subj, last = None, None
    for page in doc:
        for row in _rows(page):
            toks = [(w[4], w[0], w[2]) for w in sorted(row, key=lambda w: w[0])]
            text = [t for t, _, _ in toks]
            if term is None and "TERM" in text:
                m = re.search(r"TERM\s*:\s*(\d{4})", " ".join(text))
                term = m and int(m.group(1))
            if "Section" in text and "AB" in text:  # column header
                alias = {"S/SD": "S", "U/UD": "U"}  # spring 2020-2021 headers
                cols = {alias.get(t, t): (a + b) / 2 for t, a, b in toks if alias.get(t, t) in HEAD}
                continue
            if cols is None:
                continue
            first = toks[0]
            if re.fullmatch(r"\d{3}", first[0]) and first[1] < 100 and len(toks) > 1 and re.fullmatch(r"[A-Z&]", toks[1][0][0]):
                subj, last = first[0], None  # e.g. "266 COMP SCI"
                continue
            if "Dept." in text or "College" in text or "University" in text:
                last = None
                continue
            # locate the data part: "NUM SEC N ..." or "Course Total N ..."
            j, kind = None, None
            for k in range(len(toks) - 2):
                if re.fullmatch(r"\d{1,3}", toks[k][0]) and re.fullmatch(r"\d{3}", toks[k + 1][0]) \
                        and re.fullmatch(r"\d+", toks[k + 2][0]) and 195 < toks[k][2] < 216:  # "96 001" too
                    j, kind = k, "sec"; break
                if toks[k][0] == "Course" and toks[k + 1][0] == "Total":
                    j, kind = k, "tot"; break
            if j is None or subj is None:
                continue
            if kind == "sec":
                num, sec, n = toks[j][0], int(toks[j + 1][0]), int(toks[j + 2][0])
                rest = toks[j + 3:]; last = num
            else:
                if last is None or not re.fullmatch(r"\d+", toks[j + 2][0]):
                    continue
                num, sec, n = last, None, int(toks[j + 2][0])
                rest = toks[j + 3:]
            key = f"{subj} {int(num)}"
            c = courses.setdefault(key, {"sections": {}})
            if any(t == "***" for t, _, _ in rest):
                rec = {"n": n, "redacted": True}
            else:
                gpa, pct = None, dict.fromkeys(GRADES, 0.0)
                for t, a, b in rest:
                    if not re.fullmatch(r"\.|\d+(\.\d+)?", t):
                        continue
                    x = (a + b) / 2
                    if "." in t and len(t) == 5 and t[1] == "." and x < cols["A"] - 5:
                        gpa = float(t); continue  # Ave GPA like 3.484
                    col = min(cols, key=lambda h: abs(cols[h] - x))
                    pct[GRADES[HEAD.index(col)]] = _num(t)
                rec = {"n": n, "gpa": gpa, "pct": pct}
            if kind == "sec":
                c["sections"][sec] = rec
            else:
                c["total"] = rec
    out = {}
    for key, c in courses.items():
        tot = c.get("total")
        if tot is None and len(c["sections"]) == 1:
            tot = next(iter(c["sections"].values()))
        if tot is not None and tot["n"] != sum(r["n"] for r in c["sections"].values()):
            tot = None  # total does not add up to its sections: misread rows, never used
        out[key] = {"total": tot, "sections": c["sections"]}
    return {"term": term, "version": PARSER_VERSION, "courses": out}


def counts(rec):
    """Grade counts from a parsed row; None if redacted or inconsistent."""
    if not rec or rec.get("redacted") or "pct" not in rec:
        return None
    n, pct = rec["n"], rec["pct"]
    if abs(sum(pct.values()) - 100) > 1.0:
        return None
    c = {k: round(pct[k] * n / 100) for k in GRADES}
    if rec.get("gpa") is not None:
        letters = sum(c[k] for k in POINTS)
        if letters and abs(sum(c[k] * POINTS[k] for k in POINTS) / letters - rec["gpa"]) > 0.01:
            return None
    c["total"] = n
    return c


def load(term):
    path = os.path.join(DIR, f"{term}.json")
    if os.path.exists(path):
        d = json.load(open(path, encoding="utf-8"))
        if d.get("version") == PARSER_VERSION:
            return d
    pdf = os.path.join(DIR, f"dist-{term}.pdf")
    if not os.path.exists(pdf):
        return None
    d = parse(pdf)
    json.dump(d, open(path, "w", encoding="utf-8"), separators=(",", ":"))
    return d


def all_terms(fetch=True):
    """{term: parsed report} for every report on disk (downloading new ones when fetch)."""
    os.makedirs(DIR, exist_ok=True)
    if fetch:
        for term, url in sorted(report_links().items()):
            try:
                download(term, url)
            except Exception as e:
                print(f"  registrar {term}: {e}", flush=True)
    out = {}
    for f in sorted(os.listdir(DIR)):
        m = re.fullmatch(r"dist-(\d{4})\.pdf", f)
        if m:
            d = load(int(m.group(1)))
            if d:
                out[int(m.group(1))] = d
    return out


def _norm(name):
    return re.sub(r"[^A-Z ]", "", (name or "").upper()).strip()


def save_sections(db, term):
    """Keep who taught each section this term, keyed by subject code: grades for it arrive months later."""
    abbr2code = {a: c for c, a in db.execute("SELECT code, abbr FROM subjects")}
    out = {}
    rows = db.execute("""SELECT a.alias, cs.section, cs.type, cs.instructors FROM current_sections cs
                         JOIN course_aliases a ON a.course_id = cs.course_id WHERE cs.term = ?""", (int(term),))
    for alias, sec, typ, ins in rows:
        ab, num = alias.rsplit(" ", 1)
        if ab not in abbr2code or not sec or not str(sec).isdigit():
            continue
        names = json.loads(ins or "[]")
        if names:
            prev = out.setdefault(f"{abbr2code[ab]} {num}", {}).get(str(int(sec)))
            if prev is None or typ in ("LEC", "SEM"):
                out[f"{abbr2code[ab]} {num}"][str(int(sec))] = names
    if out:
        os.makedirs(DIR, exist_ok=True)
        json.dump(out, open(os.path.join(DIR, f"sections-{term}.json"), "w", encoding="utf-8"), separators=(",", ":"))
    return len(out)


def merge(db, fetch=True):
    """Fold the registrar reports into grade_terms / section_grades, keeping whichever source is finer.

    Course totals: the registrar is official and its total also counts redacted small sections, so it
    wins unless it holds fewer grades than MadGrades (part of a cross-listing filed elsewhere) or the
    only differences are percentage rounding on a course of 1000+ grades (MadGrades' exact counts stay). Instructor rows stay MadGrades'; a term MadGrades
    lacks gets section rows from the registrar matched to the instructors saved in sections-<term>.json.
    """
    import zlib, collections
    try:
        reports = all_terms(fetch)
    except Exception as e:  # offline: use the reports on disk
        print(f"  registrar: {e}; using reports on disk", flush=True)
        reports = all_terms(False)
    abbr = dict(db.execute("SELECT code, abbr FROM subjects"))
    alias = dict(db.execute("SELECT alias, course_id FROM course_aliases"))
    names = {_norm(n): i for i, n in db.execute("SELECT id, name FROM instructors")}
    cols = ",".join(GRADES)
    st = collections.Counter()
    for term, rep in sorted(reports.items()):
        snap_path = os.path.join(DIR, f"sections-{term}.json")
        snap = json.load(open(snap_path, encoding="utf-8")) if os.path.exists(snap_path) else {}
        per = collections.defaultdict(list)
        for key, c in rep["courses"].items():
            sc, num = key.split()
            cid = alias.get(f"{abbr.get(sc, '?')} {num}")
            if cid is not None:
                per[cid].append((key, c))
        for cid, listings in per.items():
            gs = [counts(c["total"]) for _, c in listings]
            if any(g is None for g in gs):
                st["kept: total redacted"] += 1
                continue
            reg = {k: sum(g[k] for g in gs) for k in GRADES + ["total"]}
            row = db.execute(f"SELECT {cols}, total FROM grade_terms WHERE course_id=? AND term=?", (cid, term)).fetchone()
            mg = dict(zip(GRADES + ["total"], row)) if row else None
            if mg and mg["total"] and (reg["total"] < mg["total"] or (
                    reg["total"] == mg["total"] and reg["total"] >= 1000
                    and all(abs(reg[k] - mg[k]) <= 1 for k in GRADES))):
                # fewer grades = a cross-listing the report files elsewhere; >= 1000 = percentage rounding
                st["kept: MadGrades"] += 1
            else:
                db.execute(f"INSERT OR REPLACE INTO grade_terms (course_id, term, {cols}, total) VALUES (?,?,{','.join('?' * 17)})",
                           (cid, term, *[reg[k] for k in GRADES], reg["total"]))
                st["registrar total" if mg and mg["total"] else "registrar total (MadGrades had none)"] += 1
            if db.execute("SELECT 1 FROM section_grades WHERE course_id=? AND term=? LIMIT 1", (cid, term)).fetchone():
                continue
            secs = collections.defaultdict(lambda: collections.Counter())
            who = {}
            for key, c in listings:
                for sec, rec in c["sections"].items():
                    g = counts(rec)
                    if g is None:
                        continue
                    secs[sec].update(g)
                    who.setdefault(sec, snap.get(key, {}).get(str(int(sec))))
            for sec, g in secs.items():
                for name in who.get(sec) or []:
                    iid = names.get(_norm(name))
                    if iid is None:
                        iid = -(zlib.crc32(_norm(name).encode()) % 1_000_000_000)
                        db.execute("INSERT OR IGNORE INTO instructors VALUES (?,?)", (iid, name.upper()))
                        names[_norm(name)] = iid
                    db.execute("INSERT OR IGNORE INTO section_grades VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                               (cid, term, int(sec), iid, *[g[k] for k in GRADES[:7]], g["total"]))
                    st["registrar section rows"] += 1
    return dict(st)


def check(term, db_path=os.path.join(os.path.dirname(HERE), "data", "uwcourses.db")):
    """Compare one parsed report with MadGrades rows in the database."""
    import sqlite3, collections
    d = load(term)
    db = sqlite3.connect(db_path)
    abbr = dict(db.execute("SELECT code, abbr FROM subjects"))
    alias = dict(db.execute("SELECT alias, course_id FROM course_aliases"))
    st = collections.Counter()
    # sections: one row per (course, section) in MadGrades
    sg = {}
    for cid, sec, *cnt in db.execute("SELECT course_id, section, a, ab, b, bc, c, d, f, total FROM section_grades "
                                     "WHERE term=? AND section>0 GROUP BY course_id, section", (term,)):
        sg[(cid, sec)] = cnt
    per_course = collections.defaultdict(list)
    for key, c in d["courses"].items():
        sc, num = key.split()
        cid = alias.get(f"{abbr.get(sc, '?')} {num}")
        if cid is None:
            st["course not in site"] += 1; continue
        per_course[cid].append(c)
    for cid, cs in per_course.items():  # cross-listed sections are summed, as MadGrades does
        secs = collections.defaultdict(list)
        for c in cs:
            for sec, rec in c["sections"].items():
                secs[int(sec)].append(counts(rec))
        for sec, gs in secs.items():
            m = sg.get((cid, sec))
            if m is None or any(g is None for g in gs):
                continue
            mine = [sum(g[k] for g in gs) for k in GRADES[:7]]
            st["section equal" if mine == m[:7] else "section differs"] += 1
    gt = {r[0]: r[1:] for r in db.execute("SELECT course_id, a, ab, b, bc, c, d, f, total FROM grade_terms WHERE term=?", (term,))}
    for cid, cs in per_course.items():
        gs = [counts(c["total"]) for c in cs]
        if any(g is None for g in gs) or cid not in gt:
            continue
        reg = [sum(g[k] for g in gs) for k in GRADES[:7]]
        mg = list(gt[cid][:7])
        if reg == mg:
            st["course equal"] += 1
        elif all(r >= m for r, m in zip(reg, mg)):
            st["course: registrar has more (redacted sections)"] += 1
        else:
            st["course differs"] += 1
    return dict(st)


if __name__ == "__main__":
    if "--check" in sys.argv:
        for t in sys.argv[sys.argv.index("--check") + 1:] or ["1264"]:
            print(t, check(int(t)))
        sys.exit()
    reports = all_terms(fetch="--no-fetch" not in sys.argv)
    for t, d in reports.items():
        cs = d["courses"]
        ok = sum(1 for c in cs.values() if counts(c["total"]))
        print(f"{t}: {len(cs)} courses, {ok} with usable totals")
