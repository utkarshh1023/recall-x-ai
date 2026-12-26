"""Entities and relationships from text: NER + gazetteer rules, then the dependency tree."""
import re
from dataclasses import dataclass, field

from app.nlp.gazetteer import canonical
from app.nlp.text import nlp

KINDS = {"PERSON": "person", "ORG": "organization", "EVENT": "event", "DATE": "date",
         "TECHNOLOGY": "technology", "CONCEPT": "concept"}
CANONICAL = canonical()
PROJECT = re.compile(r"\bProject ([A-Z][\w-]+)|\b([A-Z][\w-]+) project\b")
ABSOLUTE_DATE = re.compile(r"\b(\d{4}|\d{1,2}(st|nd|rd|th)?\s+(of\s+)?[A-Z][a-z]+|[A-Z][a-z]+ \d{1,2})\b")


@dataclass(frozen=True)
class Mention:
    key: str
    name: str
    kind: str


@dataclass(frozen=True)
class Relation:
    source: str
    predicate: str
    target: str
    method: str
    confidence: float
    evidence: str


@dataclass
class Extraction:
    mentions: dict[str, tuple[Mention, int]] = field(default_factory=dict)
    relations: list[Relation] = field(default_factory=list)


def normalise_key(name: str) -> str:
    key = re.sub(r"^(the|a|an)\s+", "", name.strip().lower())
    key = re.sub(r"[’']s$", "", key)
    key = re.sub(r"[,.]?\s+(inc|ltd|llc|corp|gmbh|plc|pvt ltd)\.?$", "", key)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+#./-]", "", key)).strip(" .-/")


def to_mention(text: str, label: str) -> Mention | None:
    name = re.sub(r"\s+", " ", re.sub(r"[’']s$", "", text.strip()))
    kind = KINDS.get(label)
    if (known := CANONICAL.get(name.lower())) and label in {"TECHNOLOGY", "CONCEPT", "ORG", "PERSON"}:
        return Mention(normalise_key(known[0]), *known)
    if not kind or "\n" in text or not 2 <= len(name) <= 80 or not re.search(r"[A-Za-z]{2}|\d{4}", name):
        return None
    if kind == "date" and not ABSOLUTE_DATE.search(name):
        return None  # "yesterday" or "two weeks" is not a node anyone wants in a graph
    if kind in {"person", "organization"} and (not name[0].isupper() or re.search(r"[|:;_=<>{}()\d]", name)):
        return None
    key = normalise_key(name)
    return Mention(key, re.sub(r"^(the|a|an)\s+", "", name, flags=re.I), kind) if len(key) > 1 else None


NAME_ROLES = {"nsubj", "nsubjpass", "dobj", "pobj", "conj", "appos", "poss", "attr", "dative", "agent", "npadvmod"}
NOT_NAMES = {"api", "apis", "ml", "ai", "id", "url", "ceo", "cto", "hr"}


def plausible_name(ent) -> bool:
    """The small NER model often calls a capitalised first word a person or company ('Carry cash',
    'Broken access control'). A one-word name must be tagged as a proper noun and act like a noun."""
    if ent.label_ not in {"PERSON", "ORG"} or len(ent) > 1:
        return True
    token = ent[0]
    return token.lower_ not in NOT_NAMES and token.pos_ == "PROPN" and token.dep_ in NAME_ROLES


def _subjects(verb):
    for child in verb.children:
        if child.dep_ in {"nsubj", "nsubjpass"}:
            yield child, child.dep_ == "nsubjpass"
            for c in child.conjuncts:
                yield c, child.dep_ == "nsubjpass"


def _objects(verb):
    """(token, preposition). 'deploys to AWS' gives (AWS, 'to')."""
    for child in verb.children:
        if child.dep_ in {"dobj", "attr", "oprd", "dative"}:
            yield child, ""
            yield from ((c, "") for c in child.conjuncts)
            for prep in (c for c in child.children if c.dep_ == "prep"):
                yield from ((p, prep.lower_) for p in prep.children if p.dep_ == "pobj")
        elif child.dep_ in {"prep", "agent"}:
            for p in (c for c in child.children if c.dep_ == "pobj"):
                yield p, child.lower_
                yield from ((c, child.lower_) for c in p.conjuncts)
        elif child.dep_ in {"xcomp", "advcl"} and child.pos_ == "VERB":
            yield from _objects(child)


def extract(text: str) -> Extraction:
    doc = nlp()(text[:20000])
    result = Extraction()
    at: dict[int, Mention] = {}

    def add(mention: Mention, tokens):
        found, count = result.mentions.get(mention.key, (mention, 0))
        result.mentions[mention.key] = (found, count + 1)
        for t in tokens:
            at.setdefault(t.i, found)

    for m in PROJECT.finditer(text):
        name = m[1] or m[2]
        if (span := doc.char_span(*m.span(), alignment_mode="expand")) and name.lower() not in {"the", "this", "my", "our"}:
            add(Mention(normalise_key(f"project {name}"), f"Project {name}", "project"), span)
    for ent in doc.ents:
        if ent.start not in at and plausible_name(ent) and (mention := to_mention(ent.text, ent.label_)):
            add(mention, ent)

    seen: set[tuple[str, str]] = set()

    def entity(token) -> Mention | None:
        """The entity at a token, or modifying it: 'the FastAPI backend' counts as FastAPI."""
        if token.i in at:
            return at[token.i]
        return next((at[c.i] for c in token.children if c.i in at and c.dep_ in {"compound", "amod", "nmod", "appos"}), None)

    def relate(a: Mention, predicate: str, b: Mention, method: str, confidence: float, sentence):
        if a.key != b.key and (a.key, b.key) not in seen:
            seen.update({(a.key, b.key), (b.key, a.key)})
            result.relations.append(Relation(a.key, predicate, b.key, method, confidence,
                                             re.sub(r"\s+", " ", sentence.text).strip()[:400]))

    for sent in doc.sents:
        for verb in (t for t in sent if t.pos_ in {"VERB", "AUX"}):
            negated = any(c.dep_ == "neg" for c in verb.children)
            for subject, passive in _subjects(verb):
                for obj, prep in _objects(verb):
                    a, b = entity(subject), entity(obj)
                    if not a or not b:
                        continue
                    if passive and prep == "by":
                        a, b, words = b, a, [verb.lemma_]
                    else:
                        words = [verb.lower_ if passive else verb.lemma_, prep]
                    predicate = ("not " if negated else "") + " ".join(w for w in words if w)
                    relate(a, predicate.replace("be ", "is ") if predicate != "be" else "is", b,
                           "dependency", 0.8, sent)

    def pairs(tokens, limit: int):
        found = list({at[t.i].key: at[t.i] for t in tokens if t.i in at}.values())
        if len(found) <= limit:  # long lists say little about any one pair
            yield from ((a, b) for i, a in enumerate(found) for b in found[i + 1:] if not a.kind == b.kind == "date")

    for sent in doc.sents:
        for a, b in pairs(sent, 6):
            relate(a, "mentioned with", b, "cooccurrence", 0.3, sent)
    for a, b in pairs(doc, 8):  # same passage, different sentences: the weakest evidence
        first = next(t for t in doc if at.get(t.i) == a)
        relate(a, "mentioned with", b, "cooccurrence", 0.1, first.sent)
    return result
