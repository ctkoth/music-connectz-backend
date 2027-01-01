"""The PoliticZ test: statements to agree or disagree with, and which outlooks and party platforms the answers sit closest to.

Opened from PoliticZ on ProfileZ. It is a way to work out what to declare, never the declaration itself:

- **Nothing is kept.** The answers are scored and forgotten: no row, no log line, no analytics event, no profile write. The endpoint
  does not read who is asking. The member puts a result on their profile by pressing for it, and it is private there by default.
- **It is arithmetic anybody can check.** Each outlook and each platform has a position on each statement, or none. Closeness is
  how near the answers are to those positions, counting only statements that both sides answered, and every result names
  the statements it agreed and differed on. No model runs, so it costs nothing.
- **Nothing is ranked as better.** Results are ordered by closeness alone. "Far left" and "far right" are never handed to
  anybody: those are a member's own words for themselves.
- **A party's line is its own published platform** and `PARTIES_SOURCE` says which. Where the platform is silent the position
  is "." and is not guessed. Platforms change: read the new one before changing a line here.
"""
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .politicz import POLITICS

# (id, statement, which way agreeing leans on the left-to-right line: -1 left, 1 right, 0 neither). Agreeing leans left
# as often as right, so a person who agrees with everything is not pushed to one side (tested).
STATEMENTS = (
    ("e1", "The government should make sure everybody has health care, paid for by taxes.", -1),
    ("e2", "Taxes should be lower, even if public services shrink.", 1),
    ("e3", "Workers do better when unions are strong.", -1),
    ("e4", "Most businesses would do better with fewer rules.", 1),
    ("e5", "Pay should be set by employers and workers, with no legal minimum wage.", 1),
    ("e6", "Energy, water and railways should be owned by the public.", -1),
    ("s1", "Abortion should be legal in most cases.", -1),
    ("s2", "Marriage should only mean one man and one woman.", 1),
    ("s3", "Schools should teach more about racism in the country's history.", -1),
    ("s4", "Society works best when it holds on to its long-standing traditions.", 1),
    ("s5", "Religious faith should help shape the laws.", 1),
    ("s6", "People should be able to change the gender on their official papers.", -1),
    ("l1", "Marijuana should be legal for adults.", 0),
    ("l2", "Police should have more power and money to fight crime.", 0),
    ("l3", "Adults should be able to own guns with few limits.", 0),
    ("l4", "The government should be able to watch what people do online to catch threats.", 0),
    ("l5", "People should be free to say things most others find offensive.", 0),
    ("l6", "The death penalty should be used for the worst crimes.", 0),
    ("n1", "Immigration should be much lower than it is now.", 1),
    ("n2", "The country should work with other countries even when that means compromise.", 0),
    ("n3", "Goods made abroad should be taxed to protect jobs at home.", 0),
    ("n4", "People living here without papers should have a way to become citizens.", -1),
    ("g1", "Protecting the environment should come before economic growth.", -1),
    ("g2", "The country should keep drilling for oil and gas.", 1),
    ("p1", "Ordinary people are ignored by a small group that runs things.", 0),
    ("p2", "Communities could run themselves without a national government.", 0),
    ("p3", "Big companies should belong to the people who work in them or to everybody, not to private owners.", 0),
)
IDS = tuple(s[0] for s in STATEMENTS)
TEXT = {s[0]: s[1] for s in STATEMENTS}
CHOICES = ((2, "Strongly agree"), (1, "Agree"), (0, "In the middle"), (-1, "Disagree"), (-2, "Strongly disagree"))
VALUES = {v for v, _ in CHOICES}
MIN_ANSWERS = 12        # fewer than this says more about the statements picked than about the person
MIN_SHARED = 6          # a comparison on fewer statements than this is not shown
MIDDLE = 0.5            # an average answer this mild leans nowhere, and is told so instead of being matched

_LETTER = {"A": 2, "a": 1, "o": 0, "d": -1, "D": -2, ".": None}


def _line(text):
    """Positions in STATEMENTS order: A strongly agrees, a agrees, o is in the middle, d and D disagree, "." takes no position."""
    marks = text.replace(" ", "")
    assert len(marks) == len(IDS), f"{len(marks)} positions for {len(IDS)} statements: {text}"
    return {i: _LETTER[m] for i, m in zip(IDS, marks)}


# The outlooks as they usually describe themselves. Members of every one of them disagree with parts of its line.
OUTLOOKS = {k: _line(v) for k, v in {
    #                     e1-e6  s1-s6  l1-l6  n1-n4 g  p
    "progressive":          "ADADDa ADADDA ADDDoD DAoA AD add",
    "liberal":              "ADadDd ADadDa aoDdad dAdA ad dDD",
    "classical_liberal":    "dAdAAD adooDa adaDAo daDa oa odD",
    "libertarian":          "DAdAAD aD.oD. ADADAD doDa da aaD",
    "conservative":         "DAdAAD DADAaD dAAoaA AdoD DA odD",
    "traditionalist":       "oaoood DADAAD DAoaoa AdaD oo add",
    "christian_democrat":   "aoaodd Daoaad doDdoD oAda ao ddD",
    "social_democrat":      "ADAdDa ADadDa adDdoD dAoa Ad oDd",
    "democratic_socialist": "ADADDA ADADDA ADdDoD DaoA AD Ada",
    "socialist":            "ADADDA ADADDa aDoDoD DaoA aD AoA",
    "communist":            "ADADDA ADADDa .oo.do DdoA ad AaA",
    "anarchist":            "ooAood ADADDA ADADAD DoDA AD AAA",
    "green":                "ADADDa ADADDA ADDDoD DAoA AD aoa",
    "nationalist":          "oaoooo daDAaD dAaaaa ADAD dA ADd",
    "populist":             "aoaado ..d... .aadaa ADAD .a Ado",
}.items()}
LABEL = dict(POLITICS)

PARTIES = ()
PARTIES_SOURCE = ""

NOTE = ("Your answers are scored and forgotten. They are not saved, not shown to anyone and not used for anything else. "
        "No result is better than another.")


def clean(answers):
    """{statement: -2..2} for the statements that were answered. Anything else is a skipped statement, never a guess."""
    out = {}
    for k, v in (answers.items() if isinstance(answers, dict) else ()):
        if k in TEXT and not isinstance(v, bool) and isinstance(v, int) and v in VALUES:
            out[k] = v
    return out


def compare(answers, line):
    """How near the answers are to one line, on the statements both answered: None when there are too few to say."""
    both = [i for i in IDS if i in answers and line[i] is not None]
    if len(both) < MIN_SHARED:
        return None
    gap = sum(abs(answers[i] - line[i]) for i in both)
    far = sum(2 + abs(line[i]) for i in both)
    return {
        "percent": round(100 * (1 - gap / far)), "compared": len(both),
        "agree": [TEXT[i] for i in sorted(both, key=lambda i: -answers[i] * line[i]) if answers[i] * line[i] > 0][:3],
        "differ": [TEXT[i] for i in sorted(both, key=lambda i: answers[i] * line[i]) if answers[i] * line[i] < 0][:3],
    }


def position(answers):
    """Where the answers fall on the left-to-right line, or "" when too few statements on it were answered."""
    signed = [answers[i] * lean for i, _, lean in STATEMENTS if lean and i in answers]
    if len(signed) < MIN_SHARED:
        return ""
    x = sum(signed) / len(signed)
    side = "right" if x > 0 else "left"
    return "center" if abs(x) < .35 else f"center_{side}" if abs(x) < 1 else side


def score(answers):
    """The whole result, from cleaned answers."""
    mild = sum(abs(v) for v in answers.values()) / len(answers) < MIDDLE

    def ranked(lines):
        rows = [{"key": k, "label": label, **c} for k, label, line in lines for c in [compare(answers, line)] if c]
        return sorted(rows, key=lambda r: -r["percent"])
    where = position(answers)
    return {
        "answered": len(answers), "of": len(IDS), "middle": mild,
        "position": {"key": where, "label": LABEL[where]} if where else None,
        "outlooks": [] if mild else ranked((k, LABEL[k], line) for k, line in OUTLOOKS.items())[:3],
        "parties": [] if mild else ranked(PARTIES),
        "parties_source": PARTIES_SOURCE,
    }


class PoliticsQuizView(APIView):
    """GET the statements, POST the answers. Reads nobody's account and writes nothing."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            "statements": [{"id": i, "text": t} for i, t, _ in STATEMENTS],
            "choices": [{"value": v, "label": label} for v, label in CHOICES],
            "min_answers": MIN_ANSWERS, "note": NOTE,
        })

    def post(self, request):
        answers = clean(request.data.get("answers") if isinstance(request.data, dict) else None)
        if len(answers) < MIN_ANSWERS:
            return Response({"detail": f"Answer at least {MIN_ANSWERS} statements first. You have answered {len(answers)}."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(score(answers))
