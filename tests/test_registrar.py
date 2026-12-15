import os, sqlite3, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import registrar  # noqa: E402

SCHEMA = os.path.join(os.path.dirname(__file__), "..", "data", "schema.sql")


def pct(**kw):
    p = dict.fromkeys(registrar.GRADES, 0.0)
    p.update(kw)
    return p


class Counts(unittest.TestCase):
    def test_percentages_back_to_counts(self):
        rec = {"n": 217, "gpa": 3.484, "pct": pct(a=42.4, ab=28.6, b=22.6, bc=2.8, c=1.4, d=1.4, f=0.9)}
        c = registrar.counts(rec)
        self.assertEqual([c[k] for k in registrar.GRADES[:7]], [92, 62, 49, 6, 3, 3, 2])

    def test_redacted_and_inconsistent(self):
        self.assertIsNone(registrar.counts(None))
        self.assertIsNone(registrar.counts({"n": 3, "redacted": True}))
        self.assertIsNone(registrar.counts({"n": 10, "gpa": 4.0, "pct": pct(a=50.0)}))  # sums to 50%
        self.assertIsNone(registrar.counts({"n": 10, "gpa": 2.0, "pct": pct(a=100.0)}))  # GPA disagrees


class Merge(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(open(SCHEMA, encoding="utf-8").read())
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute("INSERT INTO subjects VALUES ('266','COMP SCI','Computer Sciences',NULL)")
        for cid, num in ((1, 400), (2, 577), (3, 300)):
            self.db.execute("INSERT INTO course_aliases VALUES (?,?)", (f"COMP SCI {num}", cid))
        self.db.execute("INSERT INTO instructors VALUES (7,'FLORIAN HEIMERL')")
        # 400: MadGrades misses a redacted section (8 grades), 577: same students, 300: MadGrades has more
        self.db.execute("INSERT INTO grade_terms VALUES (1,1264,10,0,0,0,0,0,0," + ",".join("0" * 9) + ",10)")
        self.db.execute("INSERT INTO grade_terms VALUES (2,1264,10,0,0,0,0,0,0," + ",".join("0" * 9) + ",10)")
        self.db.execute("INSERT INTO grade_terms VALUES (3,1264,20,0,0,0,0,0,0," + ",".join("0" * 9) + ",20)")
        tot = lambda n: {"n": n, "gpa": 4.0, "pct": pct(a=100.0)}  # noqa: E731
        reports = {
            1264: {"courses": {"266 400": {"total": tot(18), "sections": {"1": tot(10), "2": {"n": 8, "redacted": True}}},
                               "266 577": {"total": tot(10), "sections": {"1": tot(10)}},
                               "266 300": {"total": tot(12), "sections": {"1": tot(12)}}}},
            1272: {"courses": {"266 400": {"total": tot(30), "sections": {"1": tot(30)}}}},
        }
        self._orig = registrar.all_terms
        registrar.all_terms = lambda fetch=True: reports
        self._dir = registrar.DIR
        registrar.DIR = os.path.join(os.path.dirname(__file__), "_tmp_registrar")
        os.makedirs(registrar.DIR, exist_ok=True)
        with open(os.path.join(registrar.DIR, "sections-1272.json"), "w") as f:
            f.write('{"266 400": {"1": ["Florian Heimerl", "New Person"]}}')

    def tearDown(self):
        registrar.all_terms = self._orig
        import shutil
        shutil.rmtree(registrar.DIR, ignore_errors=True)
        registrar.DIR = self._dir

    def total(self, cid, term):
        r = self.db.execute("SELECT total FROM grade_terms WHERE course_id=? AND term=?", (cid, term)).fetchone()
        return r and r[0]

    def test_finer_source_wins(self):
        registrar.merge(self.db, fetch=False)
        self.assertEqual(self.total(1, 1264), 18)  # registrar counts the redacted section
        self.assertEqual(self.total(2, 1264), 10)  # same students
        self.assertEqual(self.total(3, 1264), 20)  # registrar has fewer: MadGrades kept
        self.assertEqual(self.total(1, 1272), 30)  # new term from the registrar

    def test_new_term_instructors_from_snapshot(self):
        registrar.merge(self.db, fetch=False)
        rows = self.db.execute("""SELECT i.name, sg.total FROM section_grades sg JOIN instructors i ON i.id=sg.instructor_id
                                  WHERE sg.course_id=1 AND sg.term=1272 ORDER BY i.name""").fetchall()
        self.assertEqual(rows, [("FLORIAN HEIMERL", 30), ("NEW PERSON", 30)])


if __name__ == "__main__":
    unittest.main()
