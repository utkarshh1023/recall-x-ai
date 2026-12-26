"""Turn a question into a retrieval plan with cheap, inspectable rules (no LLM call)."""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.nlp.hinglish import to_english

SUBJECTS = {
    "Programming": "programming|coding|software|software engineering|software development|web development|backend|frontend",
    "AI & ML": "ai|ml|machine learning|deep learning|artificial intelligence|data science|ai and ml|ai and machine learning",
    "Cybersecurity": "cybersecurity|cyber security|security|information security|infosec",
    "Business": "business|startups|startup|entrepreneurship|marketing|strategy",
    "Career": "career|careers|jobs|job search|interviews|job interviews",
    "Finance": "finance|personal finance|money|budgeting|investing",
    "Meetings": "meetings|meeting notes", "Personal": "personal|personal life|hobbies"}


def subject_of(topic: str, known: list[str] = ()) -> str | None:
    """The category when a question is about a whole subject ('my notes about cybersecurity'). No single
    passage says 'this is about cybersecurity', so passage search cannot answer such questions."""
    plain = re.sub(r"^(?:the|my)\s+", "", topic.lower().strip(" ?.!"))
    return next((c for c in known if c.lower() == plain), None) or next(
        (c for c, names in SUBJECTS.items() if plain in names.split("|")), None)


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


@dataclass
class QueryPlan:
    original: str
    topic: str  # the question without time phrases or command words; empty means "an overview"
    intent: str = "answer"  # answer | summarise | compare | list
    since: datetime | None = None
    until: datetime | None = None
    source_types: list[str] = field(default_factory=list)
    count: int | None = None

    @property
    def multi_document(self) -> bool:
        return self.intent != "answer"


def _midnight(d: datetime) -> datetime:
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def time_window(query: str, now: datetime) -> tuple[datetime | None, datetime | None, str]:
    """(since, until, query without the phrase). 'last week' means the previous seven days up to now:
    people use it loosely, and a too-wide window costs less than a missed document."""
    day = _midnight(now)
    rules = [
        (r"\btoday\b", lambda m: (day, None)),
        (r"\byesterday\b", lambda m: (day - timedelta(days=1), day)),
        (r"\bthis week\b", lambda m: (day - timedelta(days=now.weekday()), None)),
        (r"\blast week\b", lambda m: (day - timedelta(days=now.weekday() + 7), None)),
        (r"\bthis month\b", lambda m: (day.replace(day=1), None)),
        (r"\blast month\b", lambda m: ((day.replace(day=1) - timedelta(days=1)).replace(day=1), None)),
        (r"\bthis year\b", lambda m: (day.replace(month=1, day=1), None)),
        (r"\b(?:in the |over the )?(?:last|past) (\d+) (day|week|month)s?\b",
         lambda m: (day - timedelta(days=int(m[1]) * {"day": 1, "week": 7, "month": 31}[m[2]]), None)),
        (r"\b(?:in|during|from) (" + "|".join(MONTHS) + r")(?: (\d{4}))?\b", lambda m: _month(m, now)),
    ]
    for pattern, window in rules:
        if m := re.search(pattern, query, re.I):
            since, until = window(m)
            return since, until, re.sub(r"\s+", " ", query[:m.start()] + query[m.end():]).strip()
    return None, None, query


def _month(m, now):
    month = MONTHS.index(m[1].lower()) + 1
    year = int(m[2]) if m[2] else now.year - (month > now.month)
    start = _midnight(now).replace(year=year, month=month, day=1)
    return start, (start + timedelta(days=32)).replace(day=1)


# What people ask for, and the section that usually holds it.
SECTION_WORDS = {
    "education": "education|study|studied|college|university|degree|school|qualifications?|cgpa|graduat\\w+",
    "experience": "experience|work(?:ed|s)?|jobs?|internships?|intern|employment|employers?",
    "projects": "projects?", "skills": "skills?|technologies|tech stack|tools", "achievements": "achievements?|awards?|accomplishments?",
    "certifications": "certifications?|certificates?", "conclusion": "conclusions?|concluded", "abstract": "abstract",
    "references": "references", "budget": "budget", "timeline": "timeline|schedule", "languages": "languages"}
CONTACT = re.compile(r"\b(e-?mail|mail id|phone|mobile|contact)\b(?: (?:number|no|address|id|details?))?", re.I)
CONTACT_VALUE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?<!\d)\+?\d[\d -]{8,14}\d(?!\d)")


def asks_for_section(topic: str, heading: str, title: str = "") -> bool:
    """'Where did he study?' and a section called 'Education'. Only the last heading level counts."""
    name = heading.split(" > ")[-1].lower().strip(" :")
    if not name or len(name.split()) > 4:
        return False
    names = "|".join([re.escape(name), re.escape(name.rstrip("s")),
                      *(words for key, words in SECTION_WORDS.items() if name.split()[-1].rstrip("s") == key.rstrip("s"))])
    return bool(re.search(rf"\b(?:{names})\b", topic, re.I)) and only_asks_for(topic, names, title)


GLUE = re.compile(
    r"\b(what|which|who|whom|whose|where|when|how|many|much|is|are|was|were|do|does|did|has|have|had|can|the|a|an|of|in|on|at|for|to|with|and|"
    r"he|she|they|him|his|her|hers|their|them|it|its|i|me|my|we|our|you|your|this|that|these|those|candidate|person|applicant|author|"
    r"tell|show|give|list|describe|explain|about|know|knows|build|built|make|made|get|got|use|uses|used|all|any|some|details?|section|say|"
    r"says|number|address|id|s)\b", re.I)


def only_asks_for(topic: str, names: str, title: str = "") -> bool:
    """True when nothing is left of the question besides the section's own words, grammar and the document's
    title. 'What are his skills?' passes; 'What learning rate worked for adapter training?' does not."""
    rest = re.sub(rf"\b(?:{names})\b", " ", topic, flags=re.I)
    for word in re.findall(r"\w+", title):
        rest = re.sub(rf"\b{re.escape(word)}\b", " ", rest, flags=re.I)
    return not re.sub(r"[\W_\d]+", "", GLUE.sub(" ", rest))


def labelled_line(topic: str, text: str, title: str = "") -> str | None:
    """'Which databases does he know?' and a line that starts with 'Databases:'."""
    asked = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", topic.lower())}
    for m in re.finditer(r"(?m)^\W*([A-Za-z][A-Za-z &/-]{2,30}):\s*\S.*$", text):
        label = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", m[1].lower())}
        if label and label <= asked and only_asks_for(topic, "|".join(f"{re.escape(w)}s?" for w in label), title):
            return m[0].strip()
    return None


# A question made only of these words has no topic: "what is this", "explain my latest pdf".
VAGUE = re.compile(
    r"\b(what|whats|is|are|was|does|do|did|can|you|could|explain|describe|tell|give|show|me|this|that|these|those|it|its|my|the|a|an|"
    r"of|in|about|on|from|i|have|and|all|most|recent|recently|latest|last|newest|new|first|two|three|both|one|uploaded|imported|saved|added|"
    r"documents?|docs?|files?|notes?|pdfs?|papers?|research|summary|summari[sz]e|overview|please|contents?|inside|there|here|key|main|"
    r"important|points?|takeaways?|compare|contrast|say|says|written|meaning|everything|something|library|s)\b", re.I)


SOURCES = [(r"\b(meeting|recording|transcript|audio|call)s?\b", ["audio", "transcript"]),
           (r"\b(image|photo|picture|screenshot)s?\b", ["image"]),
           (r"\b(web ?page|web article|link|url)s?\b", ["url"]),
           (r"\b(spreadsheet|csv)s?\b", ["csv"]), (r"\bpdfs?\b", ["pdf"])]
COMMAND = re.compile(
    r"^(?:please\s+)?(?:can you\s+)?(?:summari[sz]e|give me (?:a |an )?(?:summary|overview) of|compare|contrast|"
    r"what are the (?:important|key|main) (?:points|takeaways|ideas)(?: (?:from|in|of))?|"
    r"what did i (?:learn|read|write|save|note)(?: down)?(?: about)?|"
    r"which (?:projects|documents|notes|files) (?:(?:have i|did i|do i) (?:researched?|have|save|read|write)?|mention|involve|involving|discuss)"
    r"(?: (?:involving|about|on|mentioning))?|list|find|show(?: me)?|tell me about)\b", re.I)
FILLER = re.compile(
    r"\b(all|my|the|both|two|three|of|uploaded|imported|saved|recent|latest|research|documents?|docs?|files?|notes?|"
    r"papers?|meetings?|recordings?|transcripts?|audio|images?|photos?|screenshots?|pdfs?|web ?pages?|articles?|"
    r"from|in|about|on|i|and|have|a|an|please)\b", re.I)


def understand(query: str, now: datetime) -> QueryPlan:
    original, query = query, to_english(query)
    since, until, rest = time_window(query, now)
    intent = "answer"
    if re.search(r"\b(compare|contrast|differences? between|versus|vs\.?)\b", query, re.I):
        intent = "compare"
    elif re.search(r"^what did i (?:learn|read|write|save|note)\b|\b(summar\w+|overview|(?:key|main|important) (?:points|takeaways|ideas))\b", query, re.I):
        intent = "summarise"
    elif re.search(r"\b(which|list|find|show)\b.*\b(documents|notes|files|projects (?:have|did|do) i)\b", query, re.I):
        intent = "list"
    sources = [t for pattern, types in SOURCES if re.search(pattern, rest, re.I) for t in types]
    # A source word only narrows the search when it is clearly about the user's files.
    if sources and not re.search(r"\b(my|uploaded|imported|the) (?:\w+ ){0,3}?(meetings?|recordings?|transcripts?|audio|"
                                 r"images?|photos?|screenshots?|web|links?|spreadsheets?|csvs?|pdfs?)\b", rest, re.I):
        sources = []
    topic = rest.strip(" ?.!")
    if m := COMMAND.match(topic):
        remainder = topic[m.end():].strip()
        meaningful = FILLER.sub(" ", remainder).strip(" ?.,")
        topic = remainder if len(meaningful) > 2 else ""
        topic = re.sub(r"^(?:all |my |the |of |notes |documents |files |about |on |from |uploaded )+", "", topic, flags=re.I)
    count = next((n for w, n in (("two", 2), ("three", 3), ("both", 2)) if re.search(rf"\b{w}\b", query, re.I)), None)
    if not re.sub(r"[\W_]+", "", VAGUE.sub(" ", topic)):
        topic = ""
    if not topic and intent == "answer":  # "what is this": the newest document is what they are looking at
        intent = "summarise"
        count = count or (1 if not re.search(r"\b(all|documents|files|notes|everything|library)\b", query, re.I) else None)
    return QueryPlan(original, topic, intent, since, until, sources, count)
