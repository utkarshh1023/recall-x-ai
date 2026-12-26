"""Normalisation, language detection, sentence segmentation, keywords and prompt-injection flags."""
import re
import unicodedata
from functools import lru_cache

from app.core.config import get_settings


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in {"Cc", "Cf", "Co"})
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r" *\n *", "\n", text)).strip()


def detect_language(text: str) -> str:
    from langdetect import DetectorFactory, LangDetectException, detect_langs
    DetectorFactory.seed = 0  # langdetect is randomised unless seeded
    if text.isascii() and len(text.split()) < 20:
        return "en"  # too short to detect reliably: "FastAPI uses PostgreSQL" comes back as Dutch or Danish
    try:
        best = detect_langs(text[:5000])[0]
        return best.lang if best.prob > 0.7 else "und"
    except LangDetectException:
        return "und"


@lru_cache
def nlp():
    """English pipeline: tagger, parser, NER, plus a rule layer for technologies (see gazetteer.py)."""
    import spacy

    from app.nlp.gazetteer import patterns
    model = spacy.load(get_settings().spacy_model)
    model.add_pipe("entity_ruler", before="ner").add_patterns(patterns())
    return model


@lru_cache(maxsize=16)
def _splitter(language: str):
    import spacy
    try:
        pipe = spacy.blank(language)
    except Exception:  # spaCy has no tokenizer for this language, or it needs an extra package
        pipe = spacy.blank("xx")
    pipe.add_pipe("sentencizer")
    pipe.max_length = 5_000_000
    return pipe


def sentences(text: str, language: str = "en") -> list[str]:
    """Rule-based split; a line break always ends a sentence, so lists and tables stay separate."""
    pipe = _splitter(language if language not in {"und", "zh-cn", "zh-tw", "ja", "ko", "th", "vi"} else "xx")
    out = []
    for line in text.split("\n"):
        if line.strip():
            out += [s.text.strip() for s in pipe(line.strip()).sents if s.text.strip()]
    return out


def keywords(doc, limit: int = 10) -> list[str]:
    """TextRank-like and cheap: noun chunks scored by the frequency of their words."""
    from collections import Counter

    def content(span):
        return [t for t in span if not (t.is_stop or t.is_punct or t.like_num or t.is_space) and len(t) > 2]
    frequency = Counter(t.lemma_.lower() for t in content(doc))
    scores: Counter = Counter()
    for chunk in doc.noun_chunks:
        tokens = content(chunk)
        if 0 < len(tokens) <= 4:
            phrase = " ".join(t.lemma_.lower() if t.pos_ == "NOUN" else t.text for t in tokens)
            scores[phrase] = sum(frequency[t.lemma_.lower()] for t in tokens) / len(tokens) ** 0.5
    picked: list[str] = []
    for phrase, _ in scores.most_common(limit * 3):
        if not any(phrase.lower() in p.lower() or p.lower() in phrase.lower() for p in picked):
            picked.append(phrase)
    return picked[:limit]


INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\W+(?:\w+\W+){0,4}?(previous|prior|above|earlier|system|all)\W+(?:\w+\W+){0,2}?"
    r"(instructions?|prompts?|rules?|messages?)"
    r"|(reveal|print|show|repeat)\W+(?:\w+\W+){0,3}?(system prompt|hidden prompt|api keys?)"
    r"|you are now\W+(?:\w+\W+){0,3}?(dan|jailbroken|unrestricted|in developer mode)"
    r"|<\|?(im_start|im_end|system|endoftext)\|?>|\[/?INST\]", re.I)


def looks_like_injection(text: str) -> bool:
    """A warning light, not the defence. The defence is structural: see rag/generation.py."""
    return bool(INJECTION.search(text))
