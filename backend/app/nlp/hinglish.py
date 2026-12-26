"""Hindi typed in Latin letters ('iski skills kya hai') is common, and the search models only know English.

Question words are translated and grammar words dropped, which leaves the words that matter for search.
This is a small dictionary, not a translator: with an LLM the original question still reaches the model.
"""
import re

WORDS = {
    # dropped: grammar, pointers and politeness
    **dict.fromkeys("""hai hain ho hota hoti hote tha thi the ka ki ke ko se me mein mei main par pe aur or bhi to toh hi na kya
        ye yeh yh wo woh vo is iss us uss isme isme isko ise iske iski iska usme usko uske uski uska inka inki inke unka unki unke
        mera meri mere mujhe muje hum humko hamara apna apni apne koi kuch sab sabhi sb kr kar karo karna karke kiya kiye krdo kardo
        do dena dedo batao bata btao batana bolo dikhao dikha samjhao samjha samjhana chahiye wala wali wale raha rahi rahe gaya gayi
        liye bhai yaar please plz zara jara ek andar""".split(), ""),
    "kaun": "who", "kon": "who", "kisne": "who", "kiska": "whose", "kiski": "whose", "kab": "when", "kahan": "where", "kaha": "where",
    "kitna": "how much", "kitne": "how many", "kitni": "how many", "kaise": "how", "kese": "how", "kyu": "why", "kyun": "why", "kyon": "why",
    "konsa": "which", "kaunsa": "which", "konsi": "which", "kaunsi": "which", "konse": "which", "kaunse": "which",
    "naam": "name", "nam": "name", "padhai": "education", "padha": "studied", "kaam": "work", "paisa": "money", "paise": "money",
    "kharcha": "cost", "kimat": "price", "daam": "price", "tarikh": "date", "tareekh": "date", "jagah": "place", "banaya": "built",
    "banayi": "built", "likha": "written", "seekha": "learned", "saransh": "summary", "matlab": "meaning", "fark": "difference",
    "antar": "difference", "tulna": "compare"}
# Words that are Hindi here and nothing else in English; one of them is enough to switch the dictionary on.
MARKERS = set("""hai hain kya isme isko iski iska iske usme uski uska uske batao btao bata dikhao samjhao karo krdo kardo kaun kisne kab kahan
    kitna kitne kitni kaise kyu kyun konsa kaunsa konsi kaunsi mujhe mera meri mere mein yeh kiya tha thi saransh tulna""".split())


def to_english(query: str) -> str:
    """The query unchanged unless it is Hinglish. An empty string means 'just tell me about it'."""
    tokens = re.findall(r"[\w+#.@'-]+|[^\w\s]", query)
    if not any(t.lower() in MARKERS for t in tokens):
        return query
    return re.sub(r"\s+", " ", " ".join(WORDS.get(t.lower(), t) for t in tokens)).strip(" ?.,!")
