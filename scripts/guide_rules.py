# -*- coding: utf-8 -*-
"""Read the sentences of a UW Guide requirement: "Complete two of the following", "one course from each area" ...

read(text) returns a reading:
    k     "n" courses, "cr" credits, "all", "g" groups, or None when the text states no rule
    n, c  courses and credits asked for (a rule may name both)
    ok    False when the text holds a condition we do not model; the block then stays listed and uncounted
For "g": pick (how many groups, 0 = every group), each ({"n", "c"} inside one group, or None = the group's own rule),
tn / tc (courses / credits over all groups together).
"""
import re

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
N = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,2})"
MIN = r"(?:(?:at least|a minimum of|minimum of|a minimum|a total of|an additional|additional|any)\s+)*"
VERB = r"(?:(?:and|then|also)\s+)?(?:(?:complete|select|choose|take|earn|pick)\s+)"
PLACES = r"(?:areas?|categor(?:y|ies)|sequences?|groups?|themes?|sub-?disciplines?|subsets?|lists?)"
CR = r"(?:credits?|cr\.?)"

# Parentheses that change nothing about the count
ASIDE = re.compile(r"\((?:[^()]*placement[^()]*|(?:please )?(?:see|refer)\b[^()]*|(?:highly |strongly )?(?:recommended|preferred)[^()]*|must be taken (?:in this order|concurrently)"
                   r"|students are encouraged[^()]*|except where noted, all [^()]* are offered[^()]*|there cannot be any overlap[^()]*|credits? may vary)\)", re.I)
# A condition: a sentence holding one of these is either understood or makes the block uncounted
LIMIT = re.compile(r"\b(must|at least|minimum|min|maximum|max|no more than|more than|only|up to|limit(?:ed)?|except|exclud\w*|includ(?:e|es|ing)|cannot|can't|may not|not (?:be|count|include|apply)|do(?:es)? not|"
                   r"unless|or higher|or above|and above|or greater|numbered|level|each|every|either|another|additional|required?|requires|requirements?|complete|select|choose|take one|credits?|courses? from)\b", re.I)
# Sentences with such words that still do not change how many courses a list asks for
PLAIN = re.compile("|".join([
    r"offered (?:every|each|in)\b", r"\bmajor is a total of \d+ credits consisting of\b", r"\b(?:fall|spring) semester only\b", r"will (?:only )?(?:be )?appl(?:y|ied) once toward", r"^[A-Z&0-9 ]+ is the best (?:option|choice)\b", r"must be taken first\b", r"^only one of these courses will be used to fulfill", r"^only one linear algebra course may count", r"^credit shortages caused by transfer", r"^any deficiency in total", r"^the calculus requirement must be met with a minimum", r"^students who complete [^.]* will fulfill",
    r"^(?:distributing|focusing) \d+ credits", r"^biocore is an? ", r"^these classes may focus on", r"^(?:a|the) (?:[\w ]+ )?list of requirements is below", r"^courses completed beyond the requirement", r"^equivalents may include", r"^(?:foundation )?courses are required with grades", r"^depth courses include both a lecture component", r"^students in all named options must complete the core requirements", r"\bnot all\b.*\boffered\b", r"^(?:students|majors) (?:should|are (?:strongly |highly )?(?:encouraged|advised)|may wish|can consult|interested)\b", r"\b(?:is|are) (?:strongly |highly )?recommended\b",
    r"\bconsult\b(?!.*\bmust\b)", r"\bgrade of\b", r"^this major requires calculus", rf"^no more than {N} credits may be counted towards? this requirement\.?$", r"^choose from the following(?: [\w ]+)?(?: courses?)?:?$", r"^prerequisites? may need", r"additional (?:requisites|prerequisites)", r"should be taken in subsequent", r"\bpreferred choices\b",
    r"^(?:see|refer to|visit|view)\b", r"^please (?:see|note that some)", r"\bgpa\b|grade.point", r"\bin residence\b|\bresidence requirement", r"upper.level in (?:the|this) major", r"^this (?:depth )?category (?:focuses|includes)", r"^the depth category includes",
    r"^may be taken before\b", r"^(?:these|the) courses (?:introduce|provide|are designed)", r"courses may be taken in any order", r"must be completed (?:before|prior|by the end)", r"^(?:students )?must apply and be accepted",
    r"applies to students admitted", r"students admitted in previous", r"^this requirement list should", r"follow the curriculum requirements in place", r"refer to the course guide", r"topics? (?:may )?var(?:y|ies)", r"^explore\b|^engage\b|^examine\b|^these include, but",
]), re.I)
# "Courses may not double count": the planner already counts a course once inside the major
ONCE = re.compile(r"double.?count|overlap|(?:cannot|may not|not) (?:also )?(?:be )?(?:used?|count(?:ed)?|appl(?:y|ied)|meet|fulfill|satisfy)\b.*\b(?:both|more than one|multiple|other requirements?|and (?:the )?\w+|breadth|electives?|depth|core)|"
                  r"used for credit in both|^each course may count toward only one|only (?:count|be used|satisfy|fulfill|meet)\b.*\b(?:once|one)\b.*\brequirement|not (?:already )?(?:being )?used (?:to meet|elsewhere|above)|only satisfy one|satisfy both requirements", re.I)
# What is left after the count in "two courses from ..." may not add a condition
TAIL = re.compile(r"\b(must|at least|minimum|maximum|max|more than|only|up to|includ\w*|each|every|not|except|exclud\w*|different|separate|either|level|numbered|areas?|categor\w+|groups?|themes?|subsets?|subject listings|"
                  r"or (?:above|higher|more)|above|below \d|beyond|reach|attain|bring|credits?|sequences? of|and (?:the|a) [\w ]*(?:course|seminar|capstone))\b", re.I)
OPTION = re.compile(r"^(?:and )?(?:option|sequence|track|set|pathway|path)\s*(?:[0-9]{1,2}|[a-h])\b|^or$|^or:|\bsequence(?: \(must be taken in this order\))?$", re.I)


def num(s):
    return NUM.get(s) or int(s)


def tidy(text):
    s = re.sub(r"\s+", " ", (text or "").replace("​", "").replace("\xa0", " ")).strip()
    s = re.sub(r"[‘’]", "'", s)
    return re.sub(r"[–—]", "-", s)


def sentences(text):
    return [x.strip() for x in re.split(r"(?<=[.;!?])\s+(?=[A-Z(\"])|\n", text) if x.strip()]


def credits_in(s):
    """Take '(at least 6 credits)' / 'and at least 3 credits' / 'for a total of 12 credits' out of a tail: (rest, credits)."""
    m = re.search(rf"[,(]?\s*(?:for|and|totaling|with)?\s*{MIN}({N})(?:\+)?[ -]{CR}(?: (?:minimum|total|each course))?(?: required)?\s*\)?(?=$|[\s,.;:)])", s)
    if not m or re.search(r"\bor\s*$", s[:m.start()]):
        return s, None
    return (s[:m.start()] + " " + s[m.end():]).strip(), num(m.group(1))


def safe(tail):
    return not TAIL.search(tail)


def group_rule(s):
    """Rules over several lists."""
    one = rf"(?:{VERB})?{MIN}"
    kinds = rf"(?:[\w&/'-]+ ){{0,4}}?{PLACES}"
    paren = r"(?:\s*\([^()]*\))?"
    end = r"(?: (?:below|listed below|above|of study|\(below\)))?[ .:]*$"

    def unit(m_n, m_u):
        return {"c": num(m_n)} if m_u.startswith("cr") else {"n": num(m_n)}

    rest, extra = s, None
    m = re.match(rf"^{one}({N}) courses? and {MIN}({N}) {CR} (?:from|in) each(?: of)?(?: the)?(?: following)? {kinds}{paren}{end}", s)
    if m:
        return {"k": "g", "pick": 0, "each": {"n": num(m.group(1)), "c": num(m.group(2))}}
    # "one course from each of four thematic areas (...) for a total of at least 12 credits"
    m = re.match(rf"^(.*?)(?: for a total of (?:at least )?({N}) {CR}| \({N} {CR}\))?{end}", s)
    if m:
        rest, extra = m.group(1), m.group(2) and num(m.group(2))
    m = re.match(rf"^{one}({N}) (courses?|{CR}),? (?:from|in|for) (?:each(?: of)?|every)(?: the| these)?(?: following)?(?: {N})? ?{kinds}{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": 0, "each": unit(m.group(1), m.group(2)), "tc": extra}
    m = re.match(rf"^{one}({N}) courses?,? (?:one|1) (?:each )?from(?: each(?: of)?)?(?: (?:these|the))?(?: following)?(?: {kinds})?{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": num(m.group(1)), "each": {"n": 1}, "exact": True, "tc": extra}
    # "four courses from at least three of the following groups", "12 credits across at least three categories"
    m = re.match(rf"^{one}({N}) (courses?|{CR}) (?:from |in |distributed )?(?:across )?at least ({N})(?: different| of the following| of the| of these)? ?{kinds}{paren}{end}", rest)
    if m:
        u = unit(m.group(1), m.group(2))
        return {"k": "g", "pick": num(m.group(3)), "each": {"n": 1}, "tn": u.get("n"), "tc": u.get("c") or extra}
    # "one course from four of the eight categories"
    m = re.match(rf"^{one}({N}) (courses?|{CR}) (?:from|in) (?:each of )?{MIN}({N}) of the (?:following )?(?:{N} )?{kinds}{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": num(m.group(3)), "each": unit(m.group(1), m.group(2)), "tc": extra}
    # "one course from three different area groups for a total of three courses"
    m = re.match(rf"^{one}one course from ({N}) different {kinds}(?: for a total of ({N}) courses)?{paren}{end}", rest)
    if m and m.group(2) in (None, m.group(1)):
        return {"k": "g", "pick": num(m.group(1)), "each": {"n": 1}}
    # "Of the nine required courses, at least one course from three of these five areas": the same courses, counted again
    m = re.match(rf"^of the {N} required [\w ]*courses, (?:at least )?one course from ({N}) of these {N} {kinds}{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": num(m.group(1)), "each": {"n": 1}, "free": True}
    m = re.match(rf"^{one}({N}) of the following,? each from a different {PLACES}{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": num(m.group(1)), "each": {"n": 1}}
    # "18 credits, including at least one course in each of the four areas below"
    m = re.match(rf"^{one}({N}) (courses?|{CR})[^,;]{{0,60}},? (?:to include|including|with) {MIN}({N}) courses? (?:in|from) (?:each(?: of)?(?: the| these)?(?: {N})?|these|all(?: {N})?)(?: following)? ?{kinds}{paren}{end}", rest)
    if m:
        u = unit(m.group(1), m.group(2))
        return {"k": "g", "pick": 0, "each": {"n": num(m.group(3))}, "tn": u.get("n"), "tc": u.get("c")}
    # "12 credits of electives from the categories below, including one course from each category"
    m = re.match(rf"^{one}({N}) {CR}(?: of [\w ]+?)? from the categories below, including {MIN}({N}) courses? from each category{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": 0, "each": {"n": num(m.group(2))}, "tc": num(m.group(1))}
    # "6 credits; at least 3 credits must come from Set A", "two courses, at least one of which must fulfill the X requirement"
    m = re.match(rf"^{one}({N}) (courses?|{CR})(?: in [\w ,]+?)?[;,] at least ({N})(?: {CR}| courses?| of which)? must (?:come from|be from|fulfill)(?: the)? (.+?)(?: requirement)?{end}", s)
    if m:
        u = unit(m.group(1), m.group(2))
        return {"k": "g", "first": m.group(4), "pick": 0, "each": unit(m.group(3), m.group(2)), "tn": u.get("n"), "tc": u.get("c")}
    # "6 credits from one of the following categories"
    m = re.match(rf"^{one}({N}) (courses?|{CR})(?: of [\w ]+?)? (?:from|in) (?:one|a single|1)(?: of the)?(?: following)?(?: {N})? ?{kinds}{paren}{end}", rest)
    if m:
        return {"k": "g", "pick": 1, "each": unit(m.group(1), m.group(2))}
    return None


def phrase(s):
    """One lower-case clause that is a rule, or None."""
    s = re.sub(r"^and (?=" + N + r"\b)", "", s.strip(" .:;,"))
    s = re.sub(r" at an appropriate level$|(?<=course) (?:that|which) (?:deals? with|provides?) .*$|(?<=\)) (?:that|which) provides? .*$", "", s)
    m = re.match(rf"^({N}) courses and ({N}) (?:areas|categories) required$", s)
    if m:
        return {"k": "g", "pick": num(m.group(2)), "each": {"n": 1}, "tn": num(m.group(1))}
    g = group_rule(s)
    if g:
        return g
    verb = re.match(rf"^{VERB}", s)
    m = re.match(rf"^({N}) courses? (?:is|are) required$", s)
    if m:
        return {"k": "n", "n": num(m.group(1))}
    s = re.sub(r" at the [1-9]00 level, select from$", " from the following", s)
    s = re.sub(r"^(one|two) courses?, choose from options$", r"\1 of the following", s)
    if re.match(rf"^{VERB}{N} credits of electives either by$", s):
        return {"k": "n", "n": 1, "opt": True}
    m = re.match(rf"^the ({N}) credit requirement may be fulfilled as either a stand-alone {N} credit course or as a set of courses as listed below$", s)
    if m:
        return {"k": "cr", "c": num(m.group(1))}
    # "either Option A or Option B", "one of the following options"
    if re.match(rf"^(?:{VERB})?either\b(?!.*\b(?:credits?|courses?)\b)", s) and (verb or "option" in s):
        return {"k": "n", "n": 1, "opt": True}
    m = re.match(rf"^(?:{VERB})?(?:(?:the )?(?:following )?)({N}) of (?:{N}|the) (?:focus areas?|emphas[ei]s|options|tracks|paths)\b", s)
    if m:
        return {"k": "n", "n": num(m.group(1)), "opt": True}
    # credits
    s = re.sub(r" from any [\w ]+ category$", " from the following", s)
    m = re.match(rf"^(?:{VERB})?{MIN}({N})(?:-{N})?(?: additional| elective)?(?:-| ){CR}(?! (?:course|class))(?: minimum)?(.*)$", s)
    if m:
        tail = m.group(2)
        bare = not tail.strip() or re.match(r"^ ?(?:required|minimum required)?$", tail)
        if (verb or bare and re.search("required", s) or re.match(r"^,? ?(?:from|of|minimum|required|in)\b", tail)) and safe(tail):
            return {"k": "cr", "c": num(m.group(1))}
        return None
    # everything in the list
    if re.match(rf"^(?:{VERB})?(?:must be completed|all|both|each|these|the)(?: of)?(?: the| these)?(?: following| required)?(?: {N})?(?: [\w&/-]+){{0,3}}?(?: courses?| classes| options?| sequences?| requirements?)?(?: below| listed below)?$", s) \
            and (verb or re.match(r"^(?:all|both)\b", s)) and safe(re.sub(r"^.*?\b(?:all|both|each|these|the)\b", "", s)) and not re.search(rf"\b{N} of\b", s):
        return {"k": "all"}
    if re.match(r"^(?:complete (?:the )?)?sequence$|^all required$", s):
        return {"k": "all"}
    if re.match(r"^required(?: courses?)?$", s):
        return {"k": "all", "weak": True}
    # courses
    ec = re.search(rf"\b({N})[ -]credit(?= (?:course|class))|\bof at least ({N}) credits(?= from| each|$)", s)
    if ec:      # "one 3-credit course": every course must carry that much
        s = re.sub(r"\s+", " ", s[:ec.start()] + s[ec.end():]).strip()
        r = phrase(s)
        return {**r, "ec": num(ec.group(1) or ec.group(2))} if r and r["k"] == "n" else None
    if re.search(rf"\bor {N}\b", s):
        return None
    rest, c = credits_in(s)
    m = re.match(rf"^(?:required )?(?:{VERB})?{MIN}({N})(?: (?:or more))?\b(.*)$", rest)
    if m:
        n, tail = num(m.group(1)), m.group(2).strip()
        noun = re.match(r"^(?:\(?\d\)? ?)?(?:(?!from\b|of\b|credits?\b)[\w&/'+-]+ ){0,5}?(courses?|class(?:es)?|options?|sequences?|labs?|electives?|set)\b(?!')(.*)$", tail)
        of = re.match(r"^(?:of|from)\b(?: (?:the|these|following))*(.*)$", tail)
        if noun and (verb or re.match(r"^[,( ]*(?:from|of|required|in|for|$)", noun.group(2))) and safe(noun.group(2)) and safe(tail[:noun.start(1)]):
            return {"k": "n", "n": n, "c": c, "opt": bool(re.match("option|seq|set", noun.group(1)))}
        if of and safe(of.group(1)) and (verb or re.match(r"^(?:of|from) (?:the following|these)", tail)):
            return {"k": "n", "n": n, "c": c, "opt": bool(re.search(r"\b(?:options|sequences|sets)\b", of.group(1)))}
        if not tail and verb:
            return {"k": "n", "n": n, "c": c}
        if not tail and "required" in rest:
            return {"k": "n", "n": n, "c": c}
    return None


SUBJ = re.compile(r"^(?:(?:all |the )?(?:[\w&]+ )?(?:students|majors)(?: choosing the [\w ]+ path)?|you) (?:must|are required to|need to|will)\s+(?:also )?|^at minimum, |^note: |^required: ", re.I)


def clause(sentence):
    """Rule in a sentence, with a leading label: 'Statistics: complete one course', 'Physics (1 course)', 'Electives - choose two'."""
    s = SUBJ.sub("", SUBJ.sub("", sentence)).strip()
    low = s.lower()
    r = phrase(low)
    if r:
        return r, ""
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*[.:;]*$", s)          # label (rule)
    if m:
        inner = m.group(2).lower()
        r = phrase(inner) or (re.match(rf"^({N}) courses?(?: required)?$", inner) and {"k": "n", "n": num(re.match(N, inner).group())}) or (re.match(rf"^({N})(?: required)$", inner) and {"k": "n", "n": num(re.match(N, inner).group())})
        if r and not LIMIT.search(re.sub(r"\brequire\w*|\badditional\b|\bcourses?\b|\blevel\b", "", m.group(1), flags=re.I)):
            return r, m.group(1)
    m = re.match(r"^(.{2,90}?)(?::| -+|--?(?=[a-zA-Z]+ (?:one|two|three|all|both|\d)\b)|-(?=(?:one|two|three) ))\s*(.+)$", s)
    if m and not LIMIT.search(re.sub(r"\brequire\w*|\badditional\b|\blevel\b", "", m.group(1), flags=re.I)):
        r = phrase(m.group(2).lower())
        if r:
            return r, m.group(1)
    return None, ""


# "30 credits in the major, as follows": the size of the major, not of a list
TOTAL = re.compile(rf"\b(?:[2-9]\d)(?: total)? {CR}\b(?:.*\b(?:major|below|as follows|follows|includ\w+|include|distributed|required|from)\b|:?$)|^{N} {CR},? as follows|courses? .*\bas follows\b|\b1[0-9]\d(?: degree)? credits\b|\btotal to 1\d\d\b|\bcredit total to\b|\bgraduation\b", re.I)
# A title, not a sentence: "Required Area Elective", "Additional Chemistry"
VERBISH = re.compile(rf"\b(?:complete|select|choose|take|must|may|can|cannot|not|no|only|up to|at least|at most|minimum|maximum|max|if|except|excluding|each|any|all|{N}|numbered)\b(?!-)", re.I)


# "These courses may also count toward ...": a permission takes nothing away
GIVES = re.compile(r"\b(?:counts?|satisf\w+|be used|apply|applies|fulfills?|recommend\w*|encouraged)\b", re.I)
TAKES = re.compile(rf"\b(?:must|not|cannot|only|no more|maximum|max|up to|at least|at most|minimum|except|exclud\w+|unless|either|each|requires?|required|complete|select|choose|{N} (?:courses?|credits?|of))\b(?! category satisf)", re.I)


def is_title(x):
    return len(x.split()) <= 9 and not VERBISH.search(re.sub(r"\((?:Required|Recommended) for [^()]*\)|\(no minimum\)|^(?:option|set|sequence|group|area) \w+\b", "", x, flags=re.I)) and not re.search(r"[.;]$", x)


def read(text):
    """Reading of a header or a lead-in paragraph."""
    out = {"k": None, "ok": True, "once": False, "label": ""}
    lines = [re.sub(r"\s+([.:;,])", r"\1", re.sub(r"\s+", " ", ASIDE.sub("", tidy(x)))).strip() for x in (text or "").split("\n")]
    for x in sentences("\n".join(lines)):
        if TOTAL.search(x):
            continue
        r, label = clause(x)
        if r:
            if out["k"]:          # two rules in one text: not modelled
                same = {k: v for k, v in r.items() if v} == {k: out.get(k) for k, v in r.items() if v}
                out["ok"] = out["ok"] and same
            else:
                out.update({k: v for k, v in r.items() if v is not None}, label=label)
            continue
        if ONCE.search(x) and not re.search(r"at least|maximum|up to", x, re.I):
            out["once"] = True
            continue
        if PLAIN.search(x) or not LIMIT.search(x) or is_title(x) or (GIVES.search(x) and not TAKES.search(x)):
            continue
        out["ok"] = False
    return out
