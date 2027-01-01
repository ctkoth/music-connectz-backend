"""The PoliticZ test: statements to agree or disagree with, and which outlooks and party platforms the answers sit closest to.

Opened from PoliticZ on ProfileZ. It is a way to work out what to declare, never the declaration itself:

- **Nothing is kept.** The answers are scored and forgotten: no row, no log line, no analytics event, no profile write. The endpoint
  does not read who is asking. The member puts a result on their profile by pressing for it, and it is private there by default.
- **It is arithmetic anybody can check.** Each outlook and each platform has a position on each statement, or none. Closeness is
  how near the answers are to those positions, counting only statements that both sides answered, and every result names
  the statements it agreed and differed on. No model runs, so it costs nothing.
- **Nothing is ranked as better.** Results are ordered by closeness alone. The extremes (communist, fascist, and far left or
  far right with them) are named only for somebody who agreed with what defines them (`DEFINES`), and say in a line what they were.
  Fascist is a result only: it is not on PoliticZ's own list, so nobody can put it on a profile from here.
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
    ("x1", "One strong leader should be able to rule without parliament or the courts getting in the way.", 0),
    ("x2", "Parties and newspapers that oppose the government should always be free to operate.", 0),
    ("x3", "A country should belong to one people with one culture.", 0),
    ("x4", "Violence is a fair way to replace a political system.", 0),
    ("t1", "The richest people should pay much higher taxes.", -1),
    ("t2", "Public college should be free.", -1),
    ("v1", "People should have to show photo ID to vote.", 1),
    ("v2", "Judges should read the constitution the way it was meant when it was written.", 1),
    ("v3", "States should decide more of the laws, and the national government fewer.", 0),
)
# What each statement is about, in the order the topics are asked. A statement sits under one topic.
TOPICS = (
    ("Economy and jobs", ("e4", "e3", "e5", "p3", "n3")),
    ("Taxes", ("e2", "t1")),
    ("Health care", ("e1",)),
    ("Abortion", ("s1",)),
    ("Religion and tradition", ("s5", "s4")),
    ("Marriage and gender", ("s2", "s6")),
    ("Education", ("t2", "s3")),
    ("Immigration", ("n1", "n4")),
    ("Crime and guns", ("l2", "l3", "l6", "l1")),
    ("Climate and energy", ("g1", "g2", "e6")),
    ("Lawmaking, courts and voting", ("v2", "v3", "v1")),
    ("Speech and privacy", ("l5", "l4", "x2")),
    ("Power and the country", ("p1", "p2", "x1", "x3", "n2", "x4")),
)
IDS = tuple(s[0] for s in STATEMENTS)
TOPIC = {i: topic for topic, ids in TOPICS for i in ids}
assert len(TOPIC) == sum(len(ids) for _, ids in TOPICS) and set(TOPIC) == set(IDS), "every statement has one topic"
TEXT = {s[0]: s[1] for s in STATEMENTS}
# What an answer stands for, in plain words: (agreeing, disagreeing). This is the member's own platform, read back topic by topic.
PLANKS = {
    "e1": ("Health care for everybody, paid for by taxes", "Health care that people and the market arrange, not the government"),
    "e2": ("Lower taxes, even with smaller public services", "Strong public services, even if taxes stay up"),
    "e3": ("Strong unions", "Less power for unions"),
    "e4": ("Fewer rules on business", "Firm rules on business"),
    "e5": ("No legal minimum wage", "A legal minimum wage"),
    "e6": ("Energy, water and rail owned by the public", "Energy, water and rail in private hands"),
    "s1": ("Legal abortion in most cases", "Abortion against the law in most cases"),
    "s2": ("Marriage as one man and one woman only", "Marriage open to same-sex couples"),
    "s3": ("More teaching about racism in the country's history", "Less focus on racism in schools"),
    "s4": ("Long-standing traditions worth holding on to", "Room to leave old traditions behind"),
    "s5": ("Laws shaped by religious faith", "Religion kept out of the laws"),
    "s6": ("The right to change gender on official papers", "Gender on official papers that stays as it is"),
    "l1": ("Legal marijuana for adults", "Marijuana against the law"),
    "l2": ("More power and money for the police", "Less power and money for the police"),
    "l3": ("Gun ownership with few limits", "Tighter limits on guns"),
    "l4": ("Online watching by the government to catch threats", "No government watching of what people do online"),
    "l5": ("Free speech, offensive words included", "Limits on speech that offends"),
    "l6": ("The death penalty for the worst crimes", "No death penalty"),
    "n1": ("Much lower immigration", "Immigration at today's level or higher"),
    "n2": ("Working with other countries, compromise included", "The country going its own way"),
    "n3": ("Taxes on foreign goods to protect jobs", "Free trade"),
    "n4": ("A way to citizenship for people here without papers", "No citizenship for people here without papers"),
    "g1": ("The environment before economic growth", "Economic growth before the environment"),
    "g2": ("More drilling for oil and gas", "An end to drilling for oil and gas"),
    "p1": ("Power taken back from the few who run things", "Trust that ordinary people already have a say"),
    "p2": ("Communities that run themselves, without a national government", "A national government"),
    "p3": ("Big companies owned by their workers or by everybody", "Big companies in private hands"),
    "x1": ("One strong leader above parliament and the courts", "Leaders held in check by parliament and the courts"),
    "x2": ("Opposition parties and newspapers always free", "Limits on opposition parties and newspapers"),
    "x3": ("One people and one culture", "A country of many peoples and cultures"),
    "x4": ("Force as a fair way to replace a system", "Change without violence"),
    "t1": ("Much higher taxes on the richest", "No much higher taxes on the richest"),
    "t2": ("Free public college", "College that students pay for"),
    "v1": ("Photo ID to vote", "Voting without a photo ID"),
    "v2": ("Judges who keep to the constitution's first meaning", "Judges who read the constitution for today"),
    "v3": ("More laws decided by the states", "More laws decided nationally"),
}
assert set(PLANKS) == set(IDS)
CHOICES = ((2, "Strongly agree"), (1, "Agree"), (0, "Neutral"), (-1, "Disagree"), (-2, "Strongly disagree"))
VALUES = {v for v, _ in CHOICES}
MIN_ANSWERS = 12        # fewer than this says more about the statements picked than about the person
MIN_SHARED = 6          # a comparison on fewer statements than this is not shown
CLOSE = 60              # an outlook less alike than this is not named
EXTREME_CLOSE = 75      # and an extreme needs more
MIDDLE = 0.5            # an average answer this mild leans nowhere, and is told so instead of being matched

_LETTER = {"A": 2, "a": 1, "o": 0, "d": -1, "D": -2, ".": None}


def _line(text):
    """Positions in STATEMENTS order: A strongly agrees, a agrees, o is in the middle, d and D disagree, "." takes no position."""
    marks = text.replace(" ", "")
    assert len(marks) == len(IDS), f"{len(marks)} positions for {len(IDS)} statements: {text}"
    return {i: _LETTER[m] for i, m in zip(IDS, marks)}


# The outlooks as they usually describe themselves. Members of every one of them disagree with parts of its line.
OUTLOOKS = {k: _line(v) for k, v in {
    #                     e1-e6  s1-s6  l1-l6  n1-n4 g  p   x    t v
    "progressive":          "ADADDa ADADDA ADDDoD DAoA AD add DADD AADDd",
    "liberal":              "ADadDd ADadDa aoDdad dAdA ad dDD DADD AadDd",
    "classical_liberal":    "dAdAAD adooDa adaDAo daDa oa odD DADD dDaao",
    "libertarian":          "DAdAAD aD.oD. ADADAD doDa da aaD DADD DDoAA",
    "conservative":         "DAdAAD DADAaD dAAoaA AdoD DA odD DAoD dDAAA",
    "traditionalist":       "oaoood DADAAD DAoaoa AdaD oo add ddad odAAa",
    "christian_democrat":   "aoaodd Daoaad doDdoD oAda ao ddD DADD aoaoo",
    "social_democrat":      "ADAdDa ADadDa adDdoD dAoa Ad oDd DADD AAddd",
    "democratic_socialist": "ADADDA ADADDA ADdDoD DaoA AD Ada DADD AADDd",
    "socialist":            "ADADDA ADADDa aDoDoD DaoA aD AoA DADo AADDo",
    "communist":            "ADADDA ADADDa .oo.do DdoA ad AaA odDA AAoDD",
    "anarchist":            "ooAood ADADDA ADADAD DoDA AD AAA DADa AaDDA",
    "green":                "ADADDa ADADDA ADDDoD DAoA AD aoa DADD AADDo",
    "nationalist":          "oaoooo daDAaD dAaaaa ADAD dA ADd ooAd odAao",
    "populist":             "aoaado ..d... .aadaa ADAD .a Ado oaod aoaoo",
    "fascist":              "ooDdoa DADaoD DAdADA ADAD dA aDD ADAA odAoD",
}.items()}
DECLARED = {k for k, _ in POLITICS}
LABEL = {**dict(POLITICS), "fascist": "Fascist"}

# The extremes. Each is named only for somebody who agrees with what makes it one, so strong ordinary views never get the label.
DEFINES = {"communist": {"p3": 1}, "fascist": {"x1": 1, "x2": -1, "x3": 1}}
FAR = {"communist": "far_left", "fascist": "far_right"}
ABOUT = {
    "progressive": "Uses government to widen rights and cut inequality, and wants change sooner rather than later.",
    "liberal": "Equal rights and personal freedom, with a market economy and a government that helps people who need it.",
    "classical_liberal": "Free markets, free speech and a small government that mostly leaves people alone.",
    "libertarian": "As little government as possible, in the economy and in private life.",
    "conservative": "Lower taxes, strong law and order, and care with changing what has worked.",
    "traditionalist": "Faith, family and custom come first, and the law should protect them.",
    "christian_democrat": "Christian values with a social safety net: conservative on family, supportive of workers and the poor.",
    "social_democrat": "A market economy with strong unions, high public spending and wide welfare.",
    "democratic_socialist": "Key services and more of the economy owned in common, reached through elections.",
    "socialist": "Workers or the public should own the economy, in place of private owners.",
    "anarchist": "No rulers and no state: people run things together, by agreement.",
    "green": "The environment comes first, with social justice and local democracy.",
    "nationalist": "The nation's own people, borders and industry come first.",
    "populist": "Ordinary people against an elite that stopped listening. It can lean left or right.",
    "communist": "Property held in common and no classes. The states that ruled in its name, such as Stalin's Soviet Union and Mao's China, "
                 "allowed one party and killed millions.",
    "fascist": "One leader, no legal opposition, and the nation above the person. Mussolini's Italy and Hitler's Germany ruled this way, "
               "and it ended in war and genocide.",
}

# The four largest US parties, read from their own platforms. "." means the platform does not say: it is never filled in from what
# its candidates or voters think. The Republican platform opposes only late-term abortion and sends the rest to the states: a "d".
PARTIES = tuple((k, label, _line(v)) for k, label, v in (
    #                                     e1-e6  s1-s6  l1-l6  n1-n4 g  p   x    t v
    ("democratic", "Democratic Party",   "adAdD. AD..D. aaD... dAdA .. a.. D..D Aa..."),
    ("republican", "Republican Party",   ".A.A.. d.DaaD .AAdA. A.AD dA a.. .... ..A.a"),
    ("libertarian", "Libertarian Party", "DAoAAD .D..Da A.ADAD D.Da da .oD DAD. DD..."),
    ("green", "Green Party",             "A.A.DA AD.... AD.D.D ...A AD ..a D... AA..."),
))
PARTIES_SOURCE = ("From the parties' own platforms: Democratic 2024, Republican 2024, and the Libertarian and Green parties' platform pages in "
                  "January 2027. Where a platform says nothing on a statement, it is left out. US parties only.")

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


def platform(answers):
    """The member's own answers as a platform: what they want on each topic, in words. Middle answers are said as undecided."""
    out = []
    for topic, ids in TOPICS:
        wants = [{"text": PLANKS[i][answers[i] < 0], "strong": abs(answers[i]) == 2} for i in ids if answers.get(i)]
        torn = [TEXT[i] for i in ids if answers.get(i) == 0]
        if wants or torn:
            out.append({"topic": topic, "wants": wants, "undecided": torn})
    return out


def score(answers):
    """The whole result, from cleaned answers."""
    mild = sum(abs(v) for v in answers.values()) / len(answers) < MIDDLE

    def ranked(lines):
        rows = [{"key": k, "label": label, **c} for k, label, line in lines for c in [compare(answers, line)] if c]
        return sorted(rows, key=lambda r: -r["percent"])

    def earned(k):
        return all(answers.get(i, 0) * way > 0 for i, way in DEFINES.get(k, {}).items())
    near = [] if mild else ranked((k, LABEL[k], line) for k, line in OUTLOOKS.items() if earned(k))
    near = [r for r in near if r["percent"] >= (EXTREME_CLOSE if r["key"] in DEFINES else CLOSE)][:3]
    for r in near:
        r.update(about=ABOUT.get(r["key"], ""), can_declare=r["key"] in DECLARED)
    where = FAR.get(near[0]["key"] if near else "") or position(answers)
    return {
        "answered": len(answers), "of": len(IDS), "middle": mild,
        "position": {"key": where, "label": LABEL[where]} if where else None,
        "platform": platform(answers),
        "outlooks": near,
        "parties": [] if mild else ranked(PARTIES),
        "parties_source": PARTIES_SOURCE,
    }


class PoliticsQuizView(APIView):
    """GET the statements, POST the answers. Reads nobody's account and writes nothing."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            "statements": [{"id": i, "text": TEXT[i], "topic": topic} for topic, ids in TOPICS for i in ids],
            "choices": [{"value": v, "label": label} for v, label in CHOICES],
            "min_answers": MIN_ANSWERS, "note": NOTE,
        })

    def post(self, request):
        answers = clean(request.data.get("answers") if isinstance(request.data, dict) else None)
        if len(answers) < MIN_ANSWERS:
            return Response({"detail": f"Answer at least {MIN_ANSWERS} statements first. You have answered {len(answers)}."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(score(answers))
