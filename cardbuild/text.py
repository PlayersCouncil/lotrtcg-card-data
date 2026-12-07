"""Game text as the dataset writes it: one line of plain text, with culture symbols as [GONDOR] and twilight as (2).

The wiki has it twice. GameText is plain already, and is where an English card's text comes from. TaggedGameText is
the same text marked up for showing a card (<keyword>, <symbol>, <br>), and the only one cards in other languages
have. Neither is the better English, since each lacks words the other has: where they differ, the report lists it.
"""
import re
import unicodedata

CULTURES = {"DUNLAND", "DWARVEN", "ELVEN", "GANDALF", "GOLLUM", "GONDOR", "ISENGARD", "MEN", "MORIA", "ORC", "RAIDER",
            "ROHAN", "SAURON", "SHIRE", "URUK-HAI", "WRAITH"}
SYMBOL_NAMES = {"URUKHAI": "URUK-HAI", "RINGWRAITH": "WRAITH"}
# "symol" is a misspelled tag the wiki has here and there
SYMBOL = re.compile(r"<(?:symbol|symol)>\s*([^<]*?)\s*</(?:symbol|symol)>", re.I)
TAG = re.compile(r"</?\w+\s*/?>")


def _symbol(name):
    name = SYMBOL_NAMES.get(name.upper(), name.upper())
    twilight = re.fullmatch(r"TWILIGHT\s*(\w+)", name)
    return f"({twilight[1]})" if twilight else f"[{name}]"


def tidy(text):
    """Mechanical faults only, never the wording: stray spaces, a missing space between two sentences, and one
    spelling for each culture symbol."""
    text = re.sub(r"\[([A-Za-z-]+)\]", lambda m: _symbol(m[1]) if _symbol(m[1])[1:-1] in CULTURES else m[0], text)
    text = re.sub(r"(?<=[a-z\d)\]][.!])(?=[A-Z][a-z])", " ", text)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"(?<=\() | (?=\))", "", text).strip()


def from_tagged(text):
    """TaggedGameText as plain text."""
    return tidy(TAG.sub(" ", SYMBOL.sub(lambda m: _symbol(m[1]), text)))


def _words(text):
    text = text.replace("–", "-").replace("−", "-").replace("’", "'")
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)).lower()
    return re.findall(r"\[[^\]]+\]|\(\w+\)|[+-]?\w[\w'-]*", text)


def same_words(plain, tagged):
    """Whether the two texts say the same, accents, case and punctuation aside. The tagged text leaves "Plays to
    your support area" out on cards that show it on their type line, which is no difference."""
    support = "plays to your support area".split()
    ours, theirs = _words(tidy(plain)), _words(from_tagged(tagged))
    def without_support(words):
        for at in range(len(words) - len(support) + 1):
            if words[at:at + len(support)] == support:
                return words[:at] + words[at + len(support):]
        return words
    return ours == theirs or without_support(ours) == without_support(theirs)
