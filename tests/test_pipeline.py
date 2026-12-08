# -*- coding: utf-8 -*-
"""Unit tests for parsing, matching, stats and the shipped database. Stdlib only.

Run: python -m unittest discover -s tests
"""
import io, json, os, re, sqlite3, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import analyze  # noqa: E402
import build_db  # noqa: E402
import extract_courses as ex  # noqa: E402
import fetch_programs as fp  # noqa: E402
import fetch_reddit as fr  # noqa: E402
import offerings  # noqa: E402
import uwapi  # noqa: E402

DB = os.path.join(ROOT, "data", "uwcourses.db")


def codes(text):
    return [key for _, key in (ex.canon(m.group(1), m.group(2))
                               for m in ex.CODE_RE.finditer(ex.join_multiword(text)))]


class ExtractTests(unittest.TestCase):
    def test_multiword_subjects(self):
        self.assertEqual(codes("我在上comp sci 300"), ["CS 300"])
        self.assertEqual(codes("poli sci 104 好水"), ["POLISCI 104"])
        self.assertEqual(codes("E C E 252 lab"), ["ECE 252"])
        self.assertEqual(codes("ed psych 301"), ["EDPSYCH 301"])

    def test_compact_and_alias_forms(self):
        self.assertEqual(codes("cs300很难"), ["CS 300"])
        self.assertEqual(codes("stats 240 和 Math 234"), ["STAT 240", "MATH 234"])

    def test_no_false_nutrisci(self):
        self.assertNotIn("NUTRISCI 300", codes("comp sci 300"))

    def test_not_part_of_longer_number(self):
        self.assertEqual(codes("room 12345"), [])


class ResolveTests(unittest.TestCase):
    def catalog(self):
        cs = {"subjectCode": "266", "shortDescription": "COMP SCI"}
        math = {"subjectCode": "600", "shortDescription": "MATH"}
        return [{"courseId": "011630", "catalogNumber": "240", "subject": cs, "allCrossListedSubjects": [cs, math]},
                {"courseId": "011630", "catalogNumber": "240", "subject": math, "allCrossListedSubjects": [cs, math]},
                {"courseId": "024510", "catalogNumber": "577", "subject": cs, "allCrossListedSubjects": []}]

    def test_crosslist_merge_and_reject(self):
        seeds = [{"code": "CS 240", "subj": "CS", "num": "240", "n": 5, "pos": 1, "neg": 0},
                 {"code": "MATH 240", "subj": "MATH", "num": "240", "n": 3, "pos": 0, "neg": 1},
                 {"code": "CS 577", "subj": "CS", "num": "577", "n": 9, "pos": 0, "neg": 0},
                 {"code": "MATH 999", "subj": "MATH", "num": "999", "n": 2, "pos": 0, "neg": 0}]
        with mock.patch.object(build_db.uwapi, "madgrades_course", return_value=[]):
            courses, rejected = build_db.resolve(seeds, self.catalog(), [])
        self.assertEqual(len(courses), 2)
        merged = courses["E011630"]
        self.assertEqual(merged["n"], 8)
        self.assertEqual(sorted(merged["seeds"]), ["CS 240", "MATH 240"])
        self.assertEqual(merged["abbr"], "COMP SCI")  # most-mentioned alias wins
        self.assertEqual([r["code"] for r in rejected], ["MATH 999"])


class StatsTests(unittest.TestCase):
    def test_gpa(self):
        g, n = analyze.gpa_of({"a": 1, "ab": 1, "b": 0, "bc": 0, "c": 0, "d": 0, "f": 1})
        self.assertAlmostEqual(g, 2.5)
        self.assertEqual(n, 3)
        self.assertEqual(analyze.gpa_of({k: 0 for k in analyze.PTS}), (None, 0))

    def test_terms(self):
        self.assertEqual(analyze.term_label(1264), "Spring 2026")
        self.assertEqual(analyze.term_label(1262), "Fall 2025")
        self.assertLess(analyze.term_year(1262), analyze.term_year(1264))
        self.assertLess(analyze.term_year(1264), analyze.term_year(1266))

    def test_ranks_ties(self):
        self.assertEqual(analyze.ranks([10, 20, 20, 30]), [1, 2.5, 2.5, 4])

    def test_spearman(self):
        x = list(range(20))
        self.assertEqual(analyze.spearman(x, [v * v for v in x])["rho"], 1.0)
        self.assertEqual(analyze.spearman(x, [-v for v in x])["rho"], -1.0)
        self.assertLess(analyze.spearman(x, [v * v for v in x], perms=200)["p"], 0.02)
        self.assertIsNone(analyze.spearman([1, 2], [3, 4]))

    def test_wls_slope(self):
        self.assertAlmostEqual(analyze.wls_slope([0, 1, 2], [1, 2, 3], [1, 5, 1]), 1.0)


class CatalogTierTests(unittest.TestCase):
    def test_compact_grades_sums_per_term_and_instructor(self):
        g = {"courseOfferings": [{"termCode": 1264, "cumulative": {"aCount": 5, "total": 8}, "sections": [
            {"sectionNumber": 1, "aCount": 2, "total": 4, "instructors": [{"id": 7, "name": "A B"}]},
            {"sectionNumber": 2, "aCount": 3, "total": 4, "instructors": [{"id": 7, "name": "A B"}, {"id": 9, "name": "C D"}]}]}]}
        terms, per = build_db.compact_grades(g)
        self.assertEqual([t for t, _ in terms], [1264])
        self.assertEqual(per[(1264, 7)], ["A B", 5, 0, 0, 0, 0, 0, 0, 8])
        self.assertEqual(per[(1264, 9)][1], 3)
        self.assertEqual(build_db.compact_grades(None), ([], {}))

    def test_catalog_tier_skips_tracked_designations(self):
        def hit(cid, num):
            return {"courseId": cid, "catalogNumber": num, "subject": {"subjectCode": "266", "shortDescription": "COMP SCI"}}
        have = {"E1": {"abbr": "COMP SCI", "num": "300"}}
        out = build_db.catalog_tier([hit("1", "300"), hit("2", "300"), hit("3", "400"), hit("4", "400")], have)
        self.assertEqual(list(out), ["E3"])  # E2 repeats a tracked code, E4 repeats E3's
        self.assertEqual(out["E3"]["source"], "catalog")


class RefreshTests(unittest.TestCase):
    def run_main(self, *argv):
        """Cache flag of every fetch build_db.main() makes before it has any course."""
        seen = {}

        class Stop(Exception):
            pass

        def catalog(term, cache=True):
            seen[term] = cache
            return []

        def mad(path, cache=True):
            seen["madgrades"] = cache
            raise Stop

        with mock.patch.object(uwapi, "enroll_catalog", catalog), mock.patch.object(uwapi, "madgrades", mad), \
                mock.patch.object(build_db, "SEED", "none"), mock.patch.object(sys, "argv", ["build_db.py", "--term", "1274", "--keep-term", "1272", *argv]), \
                mock.patch("sys.stdout", io.StringIO()):
            self.assertRaises(Stop, build_db.main)
        return seen

    def test_refresh_rereads_the_course_list_but_not_the_finished_term(self):
        self.assertEqual(self.run_main(), {"1274": True, "1272": True, "madgrades": True})
        self.assertEqual(self.run_main("--refresh"), {"1274": False, "1272": True, "madgrades": True})
        self.assertEqual(self.run_main("--grades"), {"1274": True, "1272": True, "madgrades": False})

    def test_grades_flag_reaches_each_course(self):
        for grades in (False, True):
            with mock.patch.object(uwapi, "madgrades", return_value=None) as m:
                build_db.fetch_course({"mg": {"uuid": "X"}, "source": "chat", "hit": None}, "1274", False, grades)
            self.assertEqual(m.call_args.kwargs["cache"], not grades)

    def test_a_refreshed_answer_replaces_the_cached_one(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(uwapi, "CACHE", d):
            for n, cache, want in ((1, True, 1), (2, True, 1), (2, False, 2), (3, True, 2)):
                with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(n).encode())):
                    self.assertEqual(uwapi._fetch("http://x/", {}, cache=cache), want)


class EnrollmentTests(unittest.TestCase):
    @staticmethod
    def pk(n, *secs):
        return {"enrollmentStatus": {"currentlyEnrolled": n}, "sections": [{"type": t, "sectionNumber": k} for t, k in secs]}

    def test_discussions_add_up_to_their_lecture(self):
        pks = [self.pk(20, ("LEC", "001"), ("DIS", "301")), self.pk(25, ("LEC", "001"), ("DIS", "302"))]
        self.assertEqual(build_db.lecture_enrollment(pks), 45)
        self.assertEqual(build_db.lecture_enrollment([]), 0)

    def test_lectures_with_and_without_discussions(self):
        pks = [self.pk(100, ("LEC", "001"), ("DIS", "301")), self.pk(100, ("LEC", "001"), ("DIS", "302")), self.pk(150, ("LEC", "002"))]
        self.assertEqual(build_db.lecture_enrollment(pks), 350)


class RedditTests(unittest.TestCase):
    def test_year_monotonic(self):
        years = [fr.post_year(p) for p in ["5l3qwg", "d8ymqq", "18t7mby", "1f1b25n", "1plbgr8"]]
        self.assertEqual(years, sorted(years))
        self.assertEqual(fr.post_year("1plbgr8"), 2025)

    def test_clean_title(self):
        self.assertEqual(fr.clean_title("Could I repeat Music 113 three times? - Reddit"), "Could I repeat Music 113 three times?")
        self.assertEqual(fr.clean_title("r/UWMadison on Reddit: Thoughts on Comp Sci 200?"), "Thoughts on Comp Sci 200?")
        self.assertEqual(fr.clean_title("Got put on academic probation because I got a ..."), "Got put on academic probation because I got a…")
        self.assertEqual(fr.clean_title("Math 234 Tips : r/UWMadison"), "Math 234 Tips")

    def test_tone(self):
        self.assertEqual(fr.tone("Is STAT 240 an easy A?"), 1)
        self.assertEqual(fr.tone("Failing CS 577, am I cooked"), -1)
        self.assertEqual(fr.tone("CS 577 textbook"), 0)


def meeting(days, start_ms, end_ms, kind="CLASS"):
    return {"meetingType": kind, "meetingDays": days, "meetingTimeStart": start_ms, "meetingTimeEnd": end_ms,
            "building": {"buildingName": "Chemistry Building"}, "room": "S413"}


class OfferingsTests(unittest.TestCase):
    TERM_START = 1788325200000  # 2026-09-02 05:00 UTC = local midnight in Madison (UTC-5)

    def section(self, type_, num, meetings, start=TERM_START, end=1796796000000, consent="N", mode="Classroom Instruction"):
        return {"type": type_, "sectionNumber": num, "classMeetings": meetings, "startDate": start, "endDate": end,
                "addConsent": {"code": consent}, "instructionMode": mode, "instructors": [{"name": {"first": "Ada", "last": "Lovelace"}}]}

    def package(self, pid, sections, status="OPEN", seats=5):
        return {"id": pid, "published": True, "sections": sections,
                "packageEnrollmentStatus": {"status": status, "availableSeats": seats, "waitlistTotal": 0}}

    def test_times_become_local_minutes(self):
        # Verified on the official site: 19:00-20:15 "UTC" on Tue/Thu is shown as 1:00-2:15 PM
        m = offerings.meeting(meeting("TR", 68400000, 72900000))
        self.assertEqual(m, ["TR", 780, 855, "Chemistry Building S413"])
        self.assertIsNone(offerings.meeting(meeting(None, 83100000, 90300000, "EXAM")))

    def test_offset_is_fixed_central_standard_time(self):
        self.assertEqual(offerings.local_offset_ms({"startDate": self.TERM_START}), 6 * 3600000)   # even in a September (daylight) term
        self.assertEqual(offerings.local_offset_ms({"startDate": self.TERM_START + 3600000}), 6 * 3600000)

    def test_compact_package(self):
        lec = self.section("LEC", "002", [meeting("TR", 68400000, 72900000)])
        dis = self.section("DIS", "323", [meeting("W", 81300000, 84300000)])
        base = offerings.dominant_range([self.package("1", [lec, dis])])
        out = offerings.compact([self.package("1", [lec, dis], "WAITLISTED", 0)], base)
        self.assertEqual(out[0]["st"], "W")
        self.assertEqual(out[0]["s"][0]["m"], [["TR", 780, 855, "Chemistry Building S413"]])
        self.assertEqual(out[0]["s"][0]["i"], ["Ada Lovelace"])
        self.assertNotIn("w", out[0]["s"][0])       # full-term sections carry no date range
        self.assertNotIn("on", out[0])

    def test_package_ids_stay_unique_and_sections_keep_class_numbers(self):
        # one discussion (class 21095) can pair with two lectures: the numeric package id repeats, the docId does not
        def pkg(doc, lec_no):
            lec = self.section("LEC", lec_no, [meeting("MW", 53400000, 56400000)])
            lec["classUniqueId"] = {"classNumber": 21091 if lec_no == "002" else 12586}
            dis = self.section("DIS", "325", [meeting("R", 73500000, 76500000)])
            dis["classUniqueId"] = {"classNumber": 21095}
            return {**self.package("21095", [lec, dis]), "docId": doc}
        out = offerings.compact([pkg("1272-A1-156-105-002-325", "002"), pkg("1272-A1-156-105-001-325", "001")], None)
        self.assertEqual(len({p["id"] for p in out}), 2)
        self.assertEqual([[s["k"] for s in p["s"]] for p in out], [[21091, 21095], [12586, 21095]])

    def test_part_term_sections_keep_their_dates(self):
        full = self.section("LEC", "1", [meeting("M", 68400000, 72900000)])
        half = self.section("LEC", "2", [meeting("M", 68400000, 72900000)], start=self.TERM_START + 47 * 86400000)
        base = offerings.dominant_range([self.package("1", [full]), self.package("2", [full]), self.package("3", [half])])
        out = offerings.compact([self.package("3", [half])], base)
        self.assertEqual(out[0]["s"][0]["w"][0], (self.TERM_START + 47 * 86400000) // 86400000)

    def test_consent_only_rows_collapse_to_one_marker(self):
        ind = lambda n: self.package(str(n), [self.section("IND", str(n), [], consent="I")])
        out = offerings.compact([ind(1), ind(2), ind(3)], None)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["c"], out[0]["on"]), (1, 1))
        # a real timed section is never dropped
        timed = self.package("9", [self.section("LEC", "1", [meeting("M", 68400000, 72900000)], consent="D")])
        self.assertEqual(len(offerings.compact([ind(1), timed], None)), 1)


class ProgramParseTests(unittest.TestCase):
    HTML = """<html><body><h1>Guide</h1><h1 class="page-title">Toy Science, BS</h1>
    <h2 name="requirementstext">University Requirements</h2>
    <h2 name="requirementstext">Requirements for the Major</h2>
    <h3>Core</h3>
    <table class="sc_courselist"><tbody>
      <tr><td class="codecol"><a class="bubblelink code" title="COMP SCI/​MATH 240">COMP SCI/MATH 240</a></td><td>Discrete</td><td class="hourscol">3</td></tr>
      <tr><td class="codecol"><a class="bubblelink code" title="COMP SCI 300">COMP SCI 300</a></td><td>Programming II</td><td class="hourscol">3</td></tr>
      <tr class="listsum"><td colspan="2">Total Credits</td><td class="hourscol">6</td></tr></tbody></table>
    <h3>Linear Algebra<sup>1</sup></h3>
    <table class="sc_courselist"><tbody>
      <tr><td colspan="2"><span class="courselistcomment">Complete one:</span></td><td class="hourscol"></td></tr>
      <tr><td class="codecol"><a class="bubblelink code" title="MATH 320">MATH 320</a></td><td>LA+DE</td><td class="hourscol">3</td></tr>
      <tr class="orclass"><td class="codecol"><a class="bubblelink code" title="MATH 340">MATH 340</a></td><td>Matrix</td><td class="hourscol">3</td></tr>
      <tr><td class="codecol"><a class="bubblelink code" title="MATH 341">MATH 341</a></td><td>Linear Algebra</td><td class="hourscol">3</td></tr></tbody></table>
    <h2 name="requirementstext">Honors in the Major</h2>
    <table class="sc_courselist"><tbody><tr><td class="codecol"><a class="bubblelink code" title="HONORS 100">HONORS 100</a></td><td>x</td><td class="hourscol">3</td></tr></tbody></table>
    </body></html>"""

    def test_blocks_rules_alternatives_and_skipped_sections(self):
        p = fp.parse_program(self.HTML, "/undergraduate/letters-science/toy-science/toy-science-bs/")
        self.assertEqual(p["name"], "Toy Science, BS")
        self.assertEqual(p["degree"], "BS")
        self.assertEqual([b["rule"] for b in p["blocks"]], [{"t": "all"}, {"t": "n", "n": 1}])
        core, la = p["blocks"]
        self.assertEqual(core["items"][0]["o"][0]["i"], ["COMP-SCI-240", "MATH-240"])  # cross-listing keeps both designations
        self.assertEqual(la["h"], "Linear Algebra")                                      # footnote marker stripped
        self.assertEqual([o["i"][0] for o in la["items"][0]["o"]], ["MATH-320", "MATH-340"])  # "or" row joins the row above
        self.assertEqual(len(la["items"]), 2)
        self.assertNotIn("HONORS-100", json.dumps(p))

    def test_rules(self):
        self.assertEqual(fp.parse_rule("Complete two:"), {"t": "n", "n": 2})
        self.assertEqual(fp.parse_rule("Select 6 credits from the following:"), {"t": "cr", "c": 6})
        self.assertEqual(fp.parse_rule("Complete both:"), {"t": "all"})
        self.assertEqual(fp.parse_rule("Complete either:"), {"t": "n", "n": 1})
        self.assertIsNone(fp.parse_rule("See your advisor"))

    @staticmethod
    def table(*rows, total=None):
        """rows: ("# header", hours) or ("ECON 101 & ECON 102", hours)"""
        def tr(text, hours):
            if text.startswith("#"):
                return f'<tr class="areaheader"><td colspan="2"><span class="areaheader">{text[1:].strip()}</span></td><td class="hourscol">{hours}</td></tr>'
            links = " &amp; ".join(f'<a class="bubblelink code" title="{c}">{c}</a>' for c in text.split(" & "))
            return f'<tr><td class="codecol">{links}</td><td>x</td><td class="hourscol">{hours}</td></tr>'
        body = "".join(tr(*r) for r in rows) + (f'<tr class="listsum"><td colspan="2">Total Credits</td><td class="hourscol">{total}</td></tr>' if total else "")
        return fp.BeautifulSoup(f'<table class="sc_courselist">{body}</table>', "lxml").table

    def rules(self, *rows, total=None):
        return [b["rule"] for b in fp.parse_table(self.table(*rows, total=total), "Major", "")]

    def test_header_credits_mean_choose(self):
        four = [(f"ECON 4{i}0", "") for i in range(4)]
        self.assertEqual(self.rules(("# Two Core ECON courses:", "6-8"), *four), [{"t": "n", "n": 2}])
        self.assertEqual(self.rules(("# Advanced coursework", "5"), *four), [{"t": "cr", "c": 5}])
        self.assertEqual(self.rules(("# Thesis", "12"), *four), [{"t": "all"}])

    def test_rows_with_credits_are_required_only_within_the_total(self):
        six = [(f"SOC 4{i}0", "3") for i in range(6)]
        self.assertEqual(self.rules(*six, total=18), [{"t": "all"}])
        self.assertEqual(self.rules(*six, total=3), [{"t": "info"}])
        self.assertEqual(self.rules(*six), [{"t": "info"}])
        self.assertEqual(self.rules(*six[:2]), [{"t": "all"}])

    def test_joined_row_keeps_both_courses(self):
        opt = fp.parse_table(self.table(("ECON 101 & ECON 102", "8")), "Major", "")[0]["items"][0]["o"][0]
        self.assertEqual((opt["i"], opt["and"]), (["ECON-101"], [["ECON-102"]]))

    def test_same_program_name_in_two_colleges(self):
        ps = [{"id": "biology-bs", "college": "Agricultural Life Sciences", "url": "/undergraduate/agricultural-life-sciences/x/biology-bs/"},
              {"id": "biology-bs", "college": "Letters Science", "url": "/undergraduate/letters-science/x/biology-bs/"}]
        fp.unique_ids(ps)
        self.assertEqual([p["id"] for p in ps], ["biology-bs-agricultural-life-sciences", "biology-bs"])


class GuideRuleTests(unittest.TestCase):
    """One small page per phrasing the Guide uses."""

    @staticmethod
    def table(*rows, total=None):
        """'## area|hrs', '# subheader|hrs', '> comment|hrs', 'or ECON 101|3' or 'ECON 101 & ECON 102 Title|3'; '^text' after a row is its footnote."""
        out = []
        for row in rows:
            text, _, hours = row.partition("|")
            text, _, foot = text.partition("^")
            mark = f'<span data-foot="{foot}"></span>' if foot else ""
            td = f'<td class="hourscol">{hours}</td></tr>'
            if text[0] in "#>":
                cls = "areaheader" if text.startswith("##") else "areasubheader" if text[0] == "#" else ""
                out.append(f'<tr class="{cls}"><td colspan="2"><span class="courselistcomment {cls}">{text.lstrip("#> ")}</span>{mark}</td>{td}')
                continue
            alt = text.startswith("or ")
            m = re.match(r"((?:[A-Z ]+ \d+)(?: & [A-Z ]+ \d+)*)(.*)", text[3:] if alt else text)
            links = " &amp; ".join(f'<a class="bubblelink code" title="{c}">{c}</a>' for c in m[1].split(" & "))
            out.append(f'<tr class="{"orclass" if alt else ""}"><td class="codecol">{links}{mark}</td><td>{m[2].strip() or "x"}</td>{td}')
        if total:
            out.append(f'<tr class="listsum"><td colspan="2">Total Credits</td><td class="hourscol">{total}</td></tr>')
        return f'<table class="sc_courselist"><tbody>{"".join(out)}</tbody></table>'

    def blocks(self, *parts):
        html = '<h1 class="page-title">Toy, BS</h1><h2 name="requirementstext">Requirements for the Major</h2>' + "".join(parts)
        self.page = fp.parse_program(html, "/undergraduate/letters-science/toy/toy-bs/")
        return self.page["blocks"]

    def rules(self, *rows, total=None, head="<h3>Part</h3>"):
        return [b.get("req") or b["rule"] for b in self.blocks(head, self.table(*rows, total=total))]

    def test_counts_and_credits(self):
        three = ["ECON 301|3", "ECON 302|3", "ECON 303|3"]
        for text, rule in {"Complete one of the following:": {"t": "n", "n": 1}, "Select two courses from:": {"t": "n", "n": 2},
                           "Choose 6 credits from the following:": {"t": "cr", "c": 6}, "Complete at least 3 credits from:": {"t": "cr", "c": 3},
                           "Complete all of the following:": {"t": "all"}}.items():
            self.assertEqual(self.rules("> " + text, *three), [rule], text)
            self.assertEqual(self.rules(*three, head=f"<h3>Part</h3><p>{text}</p>"), [rule], text)

    def test_doubt_stays_uncounted(self):
        three = ["ECON 301|3", "ECON 302|3", "ECON 303|3"]
        for text in ["Complete 6 credits from the following. No more than 3 credits may be seminars.", "Complete two courses. At least one must be numbered 500 or above.",
                     "Complete five of the following:", "Complete courses in consultation with your advisor:"]:
            self.assertEqual(self.rules("> " + text, *three), [{"t": "info"}], text)

    def test_options(self):
        req = self.rules("> Select one of the following options:|10", "> Option 1:", "BIOLOGY 151", "BIOLOGY 152", "> Option 2:", "ZOOLOGY 101", "ZOOLOGY 102", "BOTANY 130")
        self.assertEqual([(r["t"], r["n"], [(g["t"], g["k"], g["h"]) for g in r["g"]]) for r in req], [("g", 1, [("all", [0, 2], "Option 1"), ("all", [2, 5], "Option 2")])])
        self.assertEqual(self.page["blocks"][0]["rule"], {"t": "info"})      # pages that do not know `req` list it uncounted

    def test_one_course_from_each_area_with_a_credit_total(self):
        lists = "".join(f"<h4>{a}</h4>" + self.table(f"{a.upper()} 301|3", f"{a.upper()} 302|3", f"{a.upper()} 303|3", f"{a.upper()} 304|3", f"{a.upper()} 305|3") for a in ("Land", "People"))
        b = self.blocks("<h3>Breadth</h3><p>Complete one course from each of two thematic areas (land, people) for a total of at least 9 credits.</p>", lists)
        self.assertEqual((b[0]["req"]["n"], b[0]["req"]["tc"], [g["n"] for g in b[0]["req"]["g"]]), (2, 9, [1, 1]))

    def test_courses_from_at_least_some_groups(self):
        lists = "".join(f"<h4>Theme {n}</h4>" + self.table(*(f"SOC {n}{i}0|3" for i in range(5))) for n in (2, 3, 4))
        b = self.blocks("<h3>Themes</h3><p>Four courses from at least two of the following Theme groups.</p>", lists)
        self.assertEqual((b[0]["req"]["n"], b[0]["req"]["tn"], len(b[0]["req"]["g"])), (2, 4, 3))

    def test_required_row_after_a_choice(self):
        self.assertEqual(self.rules("> Select one of the following:|5-9", "CHEM 109", "CHEM 103 & CHEM 104", "PHYSICS 201|5", total="10-14"), [{"t": "n", "n": 1}, {"t": "all"}])

    def test_text_only_requirement_after_rows_is_listed(self):
        b = self.blocks(self.table("## Core", "PL PATH 300|4", "PL PATH 332|4", "PL PATH 333|4", "> Another PL PATH course numbered 300 and above. Cannot include PL PATH 375.|3", total="15"))
        self.assertEqual([(x["rule"], len(x["items"])) for x in b], [({"t": "all"}, 3), ({"t": "info"}, 0)])

    def test_text_only_requirement_beside_an_area_list(self):
        for rows in (["MARKETNG 305|3", "MARKETNG 310|3", "MARKETNG 460|3", "> Elective Coursework: Select a minimum of 9 additional MARKETNG credits.|9"],
                     ["> Nine credits numbered 300 or above in other engineering departments|9", "> Complete all of the following:|7", "BSE 301|3", "BSE 365|3", "BSE 401|1"],
                     ["# Arts", "> Humanities|6", "# Social Science", "ECON 101|4", "PSYCH 202|3", "SOC 134|3", "> Choose any 6 credits designated Social Science breadth.|6"]):
            self.assertEqual([b["rule"]["t"] for b in self.blocks(self.table(*rows))], ["all", "info"] + ["info"] * ("# Arts" in rows), rows)
        self.assertEqual(self.page["blocks"][1]["h"], "Social Science › Choose any 6 credits designated Social Science breadth.")

    def test_count_with_header_credits(self):
        cat = {"ASIAN-372": (1, 6), "ASIAN-351": (3, 3), "ASIAN-352": (3, 3), "ASIAN-388": (3, 3), "PHYSICS-103": (4, 4)}
        with mock.patch.dict(fp.CATALOG, {k: {"c": c, "t": "x"} for k, c in cat.items()}):
            self.assertEqual(self.rules("> Complete three of the following:|9", "ASIAN 351", "ASIAN 352", "ASIAN 372", "ASIAN 388"), [{"t": "n", "n": 3, "c": 9}])
            self.assertEqual(self.rules("> Complete two of the following:|6", "ASIAN 351", "ASIAN 352", "ASIAN 388"), [{"t": "n", "n": 2}])
            self.assertEqual(self.rules("> Complete one of the following:|5", "PHYSICS 103", "ASIAN 372", "ASIAN 375"), [{"t": "n", "n": 1, "c": 4}])

    def test_total_over_the_areas_below_keeps_them_uncounted(self):
        self.assertEqual(self.rules("## Depth", "> Choose 15 credits of depth courses from the areas below:|15", "# Studio", "> Choose 9-15 credits from the following courses:", "DS 319", "DS 341", "DS 427", "DS 429",
                                    "# Business", "> OPTIONAL - Choose up to 6 credits from the following courses:", "M H R 322", "M H R 323"), [{"t": "info"}] * 2)

    def test_text_only_area_is_listed(self):
        b = self.blocks(self.table("ANTHRO 105|3", "ANTHRO 300|3", "## Capstone Seminar:|3", "ANTHRO 490", "## ANTHRO electives|15", total="24"))
        self.assertEqual([(x["h"], x["rule"]["t"]) for x in b], [("Requirements", "all"), ("Capstone Seminar", "all"), ("ANTHRO electives", "info")])

    def test_option_with_a_text_only_part_is_not_counted(self):
        lists = lambda *more: "<h3>Focus Areas</h3><p>Complete one of the following options:</p><h4>Option 1</h4>" + self.table("> Complete one of the following:|3", "N E 525", "N E 526", *more)             + "<h4>Option 2</h4>" + self.table("> Complete one of the following:|3", "N E 506", "M E 573")  # noqa: E731
        self.assertEqual([("req" in b) for b in self.blocks(lists())], [True])
        self.assertFalse(any("req" in b or b["rule"]["t"] != "info" for b in self.blocks(lists("> At least two credits of laboratory experience|2"))))

    def test_text_outside_paragraphs_is_read(self):
        rows = self.table("## Greek", "GREEK 103 & GREEK 104|8", "## Latin", "LATIN 391|4", "## Hebrew", "HEBR 391|4")
        for text in ("<pre><span>Complete one of the following: </span></pre>", "<div>Complete one of the following:</div>"):
            self.assertEqual([b["rule"] for b in self.blocks("<h3>Language</h3>", text, rows)], [{"t": "n", "n": 1}], text)
        self.assertEqual({b["rule"]["t"] for b in self.blocks("<h3>Part</h3>", "<div><b>Complete two.</b> No more than one may be numbered below 400.</div>", self.table("ECON 301|3", "ECON 302|3", "ECON 303|3"))}, {"info"})

    def test_parent_count_equal_to_its_lists(self):
        rows = ["# Survey (complete one):|4", "LITTRANS 203", "or LITTRANS 204", "# Culture (complete two):|6", "LITTRANS 201", "LITTRANS 202", "LITTRANS 233"]
        self.assertEqual(self.rules("## Foundations (complete three distinct courses):", *rows), [{"t": "n", "n": 1}, {"t": "n", "n": 2}])
        self.assertEqual({b["x"] for b in self.page["blocks"]}, {"m"})

    def test_choice_without_a_number(self):
        self.assertEqual(self.rules("> Choose from the following courses:|6", "N E 234", "N E 505", "N E 506"), [{"t": "cr", "c": 6}])
        self.assertEqual(self.rules("> Choose from the following courses:|5-9", "CHEM 109", "> or", "CHEM 103 & CHEM 104", "CHEM 115 & CHEM 116"), [{"t": "info"}, {"t": "info"}])
        self.assertEqual(self.rules("> Choose either the Fashion Sequence or the Textiles Sequence|12", "> Choose 3 additional Design courses for 21 total credits|9", "DS 152", "DS 253", "DS 210", "DS 353"), [{"t": "info"}] * 2)

    def test_topic_rows_are_never_proof(self):
        self.blocks("<h3>Breadth</h3><p>Complete one course from:</p>", self.table("HISTORY 201 The Historian's Craft (Sparta)|3", "HISTORY 201 The Historian's Craft (1945)|3", "HISTORY 201 The Historian's Craft (Vikings)|3", "HISTORY 110 Ancient Greece|3"))
        self.assertEqual([i["o"][0].get("chk") for i in self.page["blocks"][0]["items"]], [1, 1, 1, None])

    def test_rows_approved_from_a_later_term(self):
        self.rules("> Complete one of the following:", "ENTOM 205 Our Planet (approved for enrollments Fall 2026 and later)", "LSC 251 Science (approved for enrollments Summer 2020 and later)", "PL PATH 123 Plants")
        self.assertEqual([i["o"][0].get("chk") for i in self.page["blocks"][0]["items"]], [1, None, None])

    def test_credits_of_variable_courses(self):
        with mock.patch.dict(fp.CATALOG, {"GENETICS-699": {"c": (1, 3), "t": "x"}, "GENETICS-567": {"c": (1, 1), "t": "x"}, "GENETICS-564": {"c": (3, 3), "t": "x"}}):
            req = self.rules("> Complete one of the following options|3-6", "> Option 1", "GENETICS 564", "> Option 2", "GENETICS 699", "GENETICS 567")
            self.assertEqual([g.get("c") for g in req[0]["g"]], [None, 3])
            self.rules("> Complete all of the following:", "GENETICS 699|3", "GENETICS 567|1", "GENETICS 564|3")
            fp.fill_credits([self.page])
            self.assertEqual([i["o"][0].get("m") for i in self.page["blocks"][0]["items"]], [3, None, None])

    def test_rows_that_exclude_each_other(self):
        rows = ["MATH 320^Students may only earn degree credit for MATH 320 or MATH 340, not both.", "MATH 341", "MATH 345", "MATH 319"]
        chk = lambda: [i["o"][0].get("chk") for i in self.page["blocks"][0]["items"]]  # noqa: E731
        for text, want in (("6 credits", 1), ("one course", None)):
            self.rules(f"> Complete {text} from:", *rows)
            self.assertEqual(chk(), [want, None, None, None])
        self.assertNotIn('"lim"', json.dumps(self.page))

    def test_major_cap_leaves_long_lists_uncounted(self):
        cap = "<p>Only one course taught in English can count towards the major.</p>"
        rows = self.table("> Complete 18 credits from:", *(f"FRENCH 4{i:02d}|3" for i in range(12)))
        self.assertEqual([b["rule"]["t"] for b in self.blocks(cap, "<h3>Electives</h3>", rows) + self.blocks("<h3>Electives</h3>", rows)], ["info", "cr"])

    def test_option_required_for_this_major(self):
        node = {"t": "g", "n": 1, "h": "Analytics", "g": [{"t": "all", "h": "Option 1", "items": []}, {"t": "all", "h": "Option 2 (Required for Testing Majors)", "items": []}]}
        self.assertEqual([fp.own_option(node, name)["t"] for name in ("Testing, BS", "Finance, BBA")], ["all", "g"])

    def test_credit_ranges_below_the_total(self):
        rows = ["## Applied (choose 3-6 credits from the following):|3-6", "M H R 399", "M H R 434", "M H R 441", "## Electives (choose 3-6 credits from the following):|3-6", "ACCT I S 301", "FINANCE 310", "FINANCE 320"]
        self.assertEqual([b["rule"]["t"] for b in self.blocks(self.table("## Core", "M H R 322|3", "M H R 422|3", *rows, total="15"))], ["all", "info", "info"])
        self.assertEqual([b["rule"]["t"] for b in self.blocks(self.table("## Core", "M H R 322|3", "M H R 422|3", *rows, total="12"))], ["all", "cr", "cr"])

    def test_short_lists_side_by_side_are_choices(self):
        one, two = self.table("CIV ENGR 414|3"), self.table("CIV ENGR 442|3", "CIV ENGR 445|3")
        self.assertEqual([b["rule"]["t"] for b in self.blocks("<h3>Design</h3><h4>Water</h4>", one, "<h4>Structures</h4>", two)], ["info", "info"])
        self.assertEqual([b["rule"]["t"] for b in self.blocks("<h3>Technical Electives</h3><h4>Water</h4>", one, "<h4>Structures</h4>", one, "<h4>Soil</h4>", one)], ["info"] * 3)
        self.assertEqual([b["rule"]["t"] for b in self.blocks("<h3>Prerequisites</h3><h4>Calculus</h4>", one, "<h4>Pathology</h4>", one, "<h4>Biochemistry</h4>", one)], ["all"] * 3)

    def test_cap_in_a_footnote_of_the_first_paragraph(self):
        areas = "<h3>Approaches</h3><p>1 course from each area:</p><h4>Health</h4>" + self.table("GENWS 104|3", "GENWS 521|3") + "<h4>Humanities</h4>" + self.table("GENWS 105|3", "GENWS 134|3")
        self.assertTrue(all("req" in b for b in self.blocks("<p>All majors complete 30 credits.</p>", areas)))
        self.assertFalse(any("req" in b for b in self.blocks("<p>All majors complete 30 credits.<sup>1</sup></p>", areas, '<dl class="sc_footnotes"><dt>1</dt><dd>A maximum of three courses designated as elementary level may apply in the major, overall.</dd></dl>')))

    def test_far_too_few_credits(self):
        cat = {"LAND-ARC-360": (1, 1), "PLANTSCI-380": (2, 2), "DS-221": (3, 3), "ZOOLOGY-101": (3, 3), "ZOOLOGY-102": (2, 2), "BOTANY-130": (5, 5)}
        with mock.patch.dict(fp.CATALOG, {k: {"c": c, "t": "x"} for k, c in cat.items()}):
            self.assertEqual(self.rules("> Complete two courses from:|6-7", "LAND ARC 360", "PLANTSCI 380", "DS 221", "BOTANY 130"), [{"t": "n", "n": 2, "c": 5}])
            req = self.rules("> Select one of the following options:|9-10", "> Option 1:", "ZOOLOGY 101", "ZOOLOGY 102", "> Option 2:", "ZOOLOGY 101", "ZOOLOGY 102", "BOTANY 130")
            self.assertEqual([g.get("c") for g in req[0]["g"]], [9, None])

    def test_requirements_in_words_are_listed(self):
        core = "<h3>Core</h3>" + self.table("## Required", "PSYCH 202|3", "PSYCH 225|4", "PSYCH 210|3")
        b = self.blocks("<p>A minimum of 30 credits. 15 of those credits must be numbered 300 and above.</p>", core, "<h3>Electives</h3><p>Students must complete at least 3 additional credits in PSYCH.</p>",
                        "<h3>Note on Honors</h3><p>Students must complete a thesis.</p>", "<h3>Advice</h3><p>Students may wish to see an advisor.</p>")
        self.assertEqual([(x["h"], x["rule"]["t"]) for x in b if not x["items"]], [("Whole major", "info"), ("Electives", "info")])
        b = self.blocks(self.table("## Elective II", "> Select one of the following:|3", "> Any COMP SCI course numbered 400 or above", "## Core", "E C E 252|3", "E C E 352|3", "E C E 353|3", total="12"))
        self.assertEqual([len(x["items"]) for x in b], [3, 0])

    def test_same_course_required_in_two_lists(self):
        lists = "<h3>Principles</h3>" + self.table("G L E 291|4", "I SY E 313|3", total="7") + "<h3>Required Courses</h3>" + self.table("G L E 291|4", "G L E 330|3", total="7")
        with mock.patch.dict(fp.CATALOG, {"G-L-E-291": {"c": (4, 4), "t": "x", "once": True}}):
            self.blocks(lists)
            self.assertEqual(self.page.get("twice"), ["G-L-E-291"])
        self.blocks(lists)
        self.assertNotIn("twice", self.page)

    def test_course_for_two_requirements_with_credit_counted_once(self):
        note = "<p>GEOSCI 430 may be taken to satisfy both Breadth and Communication, but the credit will only count once.</p>"
        self.blocks("<h3>Breadth</h3>", note, self.table("GEOSCI 430|3", "GEOSCI 431|3", "GEOSCI 432|3", total="9"))
        self.assertEqual(self.page.get("twice"), ["GEOSCI-430"])


@unittest.skipUnless(os.path.exists(DB), "database not built")
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(DB)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def q(self, sql):
        return self.db.execute(sql).fetchall()

    def test_integrity(self):
        self.assertEqual(self.q("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.q("PRAGMA integrity_check"), [("ok",)])

    def test_every_course_has_mentions_and_stats(self):
        self.assertEqual(self.q("SELECT COUNT(*) FROM courses c LEFT JOIN chat_mentions m ON m.course_id=c.id "
                                "WHERE m.course_id IS NULL"), [(0,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM courses WHERE id NOT IN (SELECT course_id FROM course_stats)"),
                         [(0,)])

    def test_grade_bounds(self):
        self.assertEqual(self.q("SELECT COUNT(*) FROM course_stats WHERE gpa < 0 OR gpa > 4 OR pct_a > 1"), [(0,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM grade_terms WHERE a+ab+b+bc+c+d+f > total"), [(0,)])

    def test_catalog_tier_is_broad(self):
        n = self.q("SELECT COUNT(*) FROM courses WHERE source='catalog'")[0][0]
        self.assertGreater(n, 3000)
        feat = self.q("SELECT COUNT(*) FROM courses WHERE source<>'catalog'")[0][0]
        self.assertTrue(200 < feat < 400, feat)
        graded = self.q("SELECT COUNT(*) FROM courses c JOIN course_stats s ON s.course_id=c.id "
                        "WHERE c.source='catalog' AND s.gpa IS NOT NULL")[0][0]
        self.assertGreater(graded / n, 0.7)  # most catalog courses have letter-grade history
        self.assertEqual(self.q("SELECT COUNT(*) FROM chat_mentions m JOIN courses c ON c.id=m.course_id "
                                "WHERE c.source='catalog' AND (m.mentions<>0 OR m.positive<>0 OR m.negative<>0)"), [(0,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM section_grades sg JOIN courses c ON c.id=sg.course_id "
                                "WHERE c.source<>'catalog' AND sg.section=0"), [(0,)])

    def test_reddit_titles_clean(self):
        bad = self.q("SELECT title FROM reddit_threads WHERE title LIKE 'r/UWMadison on Reddit%' OR title LIKE '% - Reddit'"
                     " OR title LIKE '%...'")
        self.assertEqual(bad, [])

    def test_offerings_have_times_for_most_offered_courses(self):
        offered = self.q("SELECT COUNT(*) FROM courses WHERE offered_now=1")[0][0]
        self.assertEqual(self.q("SELECT COUNT(*) FROM offerings")[0][0], offered)
        timed = self.q("SELECT COUNT(*) FROM offerings WHERE packages LIKE '%\"m\":[[%'")[0][0]
        self.assertGreater(timed / offered, 0.4)
        self.assertEqual(self.q("SELECT COUNT(*) FROM offerings WHERE json_valid(packages)=0"), [(0,)])

    def test_package_ids_are_unique_within_each_course(self):
        import json as _json
        for (pk,) in self.db.execute("SELECT packages FROM offerings"):
            ids = [p["id"] for p in _json.loads(pk)]
            self.assertEqual(len(ids), len(set(ids)))

    def test_no_personal_fields(self):
        cols = {r[1] for t in ("chat_mentions", "reddit_threads") for r in self.q(f"PRAGMA table_info({t})")}
        for bad in ("author", "user", "username", "sender", "wxid", "message", "text", "body"):
            self.assertNotIn(bad, cols)

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, "courses.json")), "private seed file not present")
    def test_seed_file_is_aggregate_only(self):
        with open(os.path.join(ROOT, "courses.json"), encoding="utf-8") as f:
            rows = json.load(f)
        allowed = {"code", "subj", "num", "n", "pos", "neg", "mg", "people"}
        for r in rows:
            self.assertLessEqual(set(r), allowed)


if __name__ == "__main__":
    unittest.main()
