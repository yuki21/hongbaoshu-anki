import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from spellchecker import SpellChecker

# Standard English inflections that attach directly after '~' (e.g., ~s, ~ed, ~ing)
TILDE_INFLECTIONS = (
    "s", "es", "d", "ed", "ing", "er", "ers", "or", "ors", "est", "ly",
    "al", "ive", "ous", "ment", "ments", "tion", "tions", "ation", "ations",
    "ness", "ity", "ities", "ful", "less", "able", "ible", "ize", "ise",
    "ized", "ised", "izing", "ising", "s'", "'s",
)

ABBREV_WHITELIST = {
    "sb", "sth", "pl", "etc", "adj", "adv", "vt", "vi", "prep", "conj",
    "pron", "num", "art", "int", "aux", "eg", "ie", "vs", "uk", "us", "tv",
    "cd", "id", "ok", "dna", "hiv", "phd", "ceo", "ufo", "am", "pm",
    "un", "eu", "usa", "bbc", "nba", "gdp", "mph", "km", "cm", "mm",
    "kg", "ml", "hr", "hrs", "min", "mins", "sec", "secs", "approx",
    "e.g", "i.e", "cf", "fig", "vol", "no", "nos", "p", "pp", "ch",
    "mon", "tue", "wed", "thu", "fri", "sat", "sun", "jan", "feb", "mar",
    "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}

# Targeted unambiguous OCR typos (short or multi-char OCR confusions)
EXACT_ENGLISH_FIXES = {
    "Hle": "He",
    "Tle": "The",
    "Tbe": "The",
    "Hlis": "His",
    "langwage": "language",
    "smohing": "smoking",
    "inguiry": "inquiry",
    "inguiny": "inquiry",
    "politieal": "political",
    "scom": "scorn",
    "sulbject": "subject",
    "sulject": "subject",
    "suject": "subject",
    "objectioe": "objective",
    "gool": "goal",
    "emror": "error",
    "objet": "object",
    "woas": "was",
    "woill": "will",
    "woith": "with",
    "woere": "were",
    "heary": "heavy",
    "heay": "heavy",
    "litle": "little",
    "siting": "sitting",
    "usadlly": "usually",
    "bhush": "blush",
    "fhush": "flush",
    "toctics": "tactics",
    "aceumulator": "accumulator",
    "alwcays": "always",
    "enironment": "environment",
    "enoironment": "environment",
    "betuveen": "between",
    "hinow": "know",
    "doesni": "doesn't",
    "didni": "didn't",
    "guichly": "quickly",
    "dountoun": "downtown",
    "ofthe": "of the",
    "wocas": "was",
    "hinoched": "knocked",
    "hnonledge": "knowledge",
    "zoill": "will",
    "woorh": "work",
    "unhnoun": "unknown",
    "anvay": "away",
    "honife": "knife",
    "woalhing": "walking",
    "Shahespear": "Shakespeare",
    "Cerman": "German",
    "loohed": "looked",
    "bach": "back",
    "stich": "stick",
}

EXACT_HEADWORD_FIXES = {
    # 必考词
    "juagment": "judgment",
    "tashion": "fashion",
    "mnaugurate": "inaugurate",
    "detine": "define",
    "tirst": "first",
    "eaucate": "educate",
    "gant": "giant",
    "ilness": "illness",
    "ilustrate": "illustrate",
    "paragrapn": "paragraph",
    "guit": "quit",
    "thrilt": "thrift",
    "valia": "valid",
    "inaicate": "indicate",
    "gerim": "grim",
    "geuarantee": "guarantee",
    "gquard": "guard",
    "hiteraly": "literally",
    "geuide": "guide",
    "geuilt": "guilt",
    "gerowth": "growth",
    "iocation": "location",
    "negigible": "negligible",
    "transtorm": "transform",
    "contraaict": "contradict",
    "conter": "confer",
    "iogic": "logic",
    "reguate": "regulate",
    "comain": "domain",
    "responsibilty": "responsibility",
    "superd": "superb",
    "supertluous": "superfluous",
    "arama": "drama",
    "inteligence": "intelligence",
    "inteligent": "intelligent",
    "attena": "attend",
    "extena": "extend",
    # 基础词
    "tinance": "finance",
    "tirm": "firm",
    "tancy": "fancy",
    "guick": "quick",
    "gqrasp": "grasp",
    "gqross": "gross",
    "commmon": "common",
    "fogg": "fog",
    "remeay": "remedy",
    "bilion": "billion",
    "soitow": "sorrow",
    "ctoss": "cross",
    "intluence": "influence",
    "hiberal": "liberal",
    "miitary": "military",
    "ioss": "loss",
    "retuse": "refuse",
    "regara": "regard",
    "casp": "clasp",
    "heage": "hedge",
    "gqaze": "gaze",
    "iliterate": "illiterate",
    "gqroan": "groan",
    "protile": "profile",
    "torward": "forward",
    "irame": "frame",
    "g90al": "goal",
    "lmoin": "mourn",
    "lmoin」v": "mourn",
    "iayout": "layout",
    "guery": "query",
    "guiz": "quiz",
    "rectity": "rectify",
    "temale": "female",
    "retine": "refine",
    "reluge": "refuge",
    "retusal": "refusal",
    "deea": "deed",
    "gqloomy": "gloomy",
    "sinog": "smog",
    "intrastructure": "infrastructure",
    "ieather": "leather",
    "regaraless": "regardless",
    "uprignt": "upright",
    "descena": "descend",
    "descenaant": "descendant",
    "gqraze": "graze",
    "meaal": "medal",
    "meaicine": "medicine",
    "fber": "fiber",
    "carity": "clarify",
    "classity": "classify",
    "gerade": "grade",
    "heignt": "height",
    "gow": "glow",
    "undoubtealy": "undoubtedly",
    "peacetul": "peaceful",
    "jaser": "laser",
    "manuseript": "manuscript",
    "scolal": "scold",
    "wartare": "warfare",
    "baage": "badge",
    "gqang": "gang",
    "ggauge": "gauge",
    "gqender": "gender",
    "hanay": "handy",
    "iluminate": "illuminate",
    "satisty": "satisfy",
    "famiy": "family",
    "tantasy": "fantasy",
    "preaominant": "predominant",
    "conerent": "coherent",
    "conguer": "conquer",
    "comeay": "comedy",
    "foat": "float",
    "milionaire": "millionaire",
    "ana": "and",
    "freplace": "fireplace",
    "bioody": "bloody",
    "wholy": "wholly",
    "appal appall": "appal/appall",
    "himp": "limp",
    "iinger": "linger",
    "inguistic": "linguistic",
    "iung": "lung",
    "iyric": "lyric",
    "exceea": "exceed",
    "exceeaingy": "exceedingly",
    "geum": "gum",
    "geut": "gut",
    "cowara": "coward",
    "araw": "draw",
    "torum": "forum",
    "tragrant": "fragrant",
    "iiver": "liver",
    "loage": "lodge",
    "diseretion": "discretion",
    "mut": "nut",
    "irown": "frown",
    "cralt": "craft",
    "surgcon": "surgeon",
    "putf": "puff",
    "foor": "floor",
    "geuess": "guess",
    "iandlord": "landlord",
    "iength": "length",
    "ionely": "lonely",
    "iovely": "lovely",
    "iover": "lover",
    "discourse v": "discourse",
    "progress u": "progress",
    "dise": "disc",
    "arch(a)oology": "arch(a)eology",
    "iandlady": "landlady",
    "hiberty": "liberty",
    "iiteracy": "literacy",
}

# OCR character-level substitutions (applied 1 edit at a time against dictionary)
OCR_CHAR_SWAPS = [
    ("wo", "w"),
    ("w", "u"), ("u", "w"),
    ("h", "k"), ("k", "h"),
    ("h", "n"), ("n", "h"),
    ("g", "q"), ("q", "g"),
    ("e", "c"), ("c", "e"),
    ("o", "e"), ("e", "o"),
    ("o", "a"), ("a", "o"),
    ("a", "d"), ("d", "a"),
    ("l", "i"), ("i", "l"),
    ("l", "t"), ("t", "l"),
    ("r", "v"), ("v", "r"),
    ("f", "t"), ("t", "f"),
    ("m", "rn"), ("rn", "m"),
    ("d", "cl"), ("cl", "d"),
    ("w", "vv"), ("vv", "w"),
    ("n", "ri"), ("ri", "n"),
    ("r", "t"), ("t", "r"),
    ("b", "h"), ("h", "b"),
]


PROPER_NOUN_MAP = {
    "april": "April",
    "august": "August",
    "bible": "Bible",
    "catholic": "Catholic",
    "celsius": "Celsius",
    "christ": "Christ",
    "christian": "Christian",
    "christmas": "Christmas",
    "december": "December",
    "easter": "Easter",
    "english": "English",
    "europe": "Europe",
    "european": "European",
    "february": "February",
    "french": "French",
    "friday": "Friday",
    "greek": "Greek",
    "internet": "Internet",
    "january": "January",
    "jew": "Jew",
    "jewish": "Jewish",
    "july": "July",
    "june": "June",
    "latin": "Latin",
    "marxist": "Marxist",
    "monday": "Monday",
    "moslem": "Moslem",
    "muslim": "Muslim",
    "negro": "Negro",
    "november": "November",
    "october": "October",
    "ok": "OK",
    "olympic": "Olympic",
    "pacific": "Pacific",
    "roman": "Roman",
    "saturday": "Saturday",
    "september": "September",
    "spanish": "Spanish",
    "sunday": "Sunday",
    "tv": "TV",
    "thursday": "Thursday",
    "tuesday": "Tuesday",
    "wednesday": "Wednesday",
    "x-ray": "X-ray",
}


def _normalize_headword_case(w: str) -> str:
    low = w.lower()
    if low in PROPER_NOUN_MAP:
        return PROPER_NOUN_MAP[low]
    return low


class OCRCleaner:
    def __init__(self, extra_words: Iterable[str] = ()):
        self.spell = SpellChecker(distance=1)
        self.known: set[str] = set(self.spell.word_frequency.dictionary.keys())
        self.known.update(ABBREV_WHITELIST)

        sys_dict = Path("/usr/share/dict/words")
        if sys_dict.exists():
            for line in sys_dict.read_text(encoding="utf-8", errors="ignore").splitlines():
                w = line.strip()
                if w and w.isalpha():
                    self.known.add(w.lower())

        for w in extra_words:
            for part in re.split(r"[/\s,;]+", w):
                part = part.replace("(", "").replace(")", "").strip().lower()
                if part and part.isalpha():
                    self.known.add(part)
                    self.spell.word_frequency.load_words([part])

        self.spell_cache: dict[str, str] = {}
        self.replacement_counts: Counter[tuple[str, str]] = Counter()
        self.zh_fix_counts: Counter[str] = Counter()

    def _ocr_candidates(self, word_low: str) -> list[str]:
        cands: list[str] = []
        for src, dst in OCR_CHAR_SWAPS:
            start = 0
            while True:
                idx = word_low.find(src, start)
                if idx == -1:
                    break
                cand = word_low[:idx] + dst + word_low[idx + len(src):]
                if cand in self.known:
                    cands.append(cand)
                start = idx + 1
        return cands

    def _best_correction(self, token: str, is_sentence_start: bool) -> str:
        if token in EXACT_ENGLISH_FIXES:
            return EXACT_ENGLISH_FIXES[token]

        # Skip short tokens, abbreviations, acronyms, or mid-sentence capitalized proper nouns
        if len(token) < 4:
            return token
        if token.isupper():
            return token
        if token[0].isupper() and not is_sentence_start:
            return token

        low = token.lower()
        if low in self.known:
            return token

        # Skip words ending with common suffixes of valid stems not in basic dict
        # (only fix if we find a high-confidence replacement)
        if low in self.spell_cache:
            fixed_low = self.spell_cache[low]
        else:
            fixed_low = low
            # 1. Prefer OCR-specific 1-swap candidates ranked by word frequency
            ocr_cands = self._ocr_candidates(low)
            if ocr_cands:
                best = max(ocr_cands, key=lambda c: self.spell.word_frequency[c])
                if self.spell.word_frequency[best] > 0 or len(ocr_cands) == 1:
                    fixed_low = best

            # 2. Fallback to pyspellchecker distance=1 if strongly attested
            if fixed_low == low:
                cand = self.spell.correction(low)
                if cand and cand != low and cand in self.known:
                    # Only accept distance=1 single-edit replacements with good frequency
                    if self.spell.word_frequency[cand] >= 5:
                        fixed_low = cand

            self.spell_cache[low] = fixed_low

        if fixed_low == low:
            return token

        if token[0].isupper():
            return fixed_low[0].upper() + fixed_low[1:]
        return fixed_low

    def fix_english_in_text(self, text: str) -> str:
        if not text:
            return text

        # Protect [...] IPA blocks and tokens containing '~'
        protected_spans: list[tuple[int, int]] = []
        for m in re.finditer(r"\[[^\]\n]{1,80}\]|\b\w*~\w*\b", text):
            protected_spans.append((m.start(), m.end()))

        def in_protected(pos: int) -> bool:
            return any(a <= pos < b for a, b in protected_spans)

        out: list[str] = []
        last = 0
        for m in re.finditer(r"(?<![A-Za-z])[A-Za-z]{2,}(?![A-Za-z])", text):
            if in_protected(m.start()):
                continue
            # Check if word is attached to '~' or apostrophe (e.g. didn't, couldn't, one's)
            before_ch = text[m.start() - 1] if m.start() > 0 else " "
            after_ch = text[m.end()] if m.end() < len(text) else " "
            if before_ch in ("~", "'", "’") or after_ch in ("~", "'", "’"):
                continue

            prefix_ctx = text[max(0, m.start() - 4):m.start()].rstrip()
            is_sent_start = (m.start() == 0) or (len(prefix_ctx) > 0 and prefix_ctx[-1] in ".!?：:\n/")

            tok = m.group(0)
            fixed = self._best_correction(tok, is_sent_start)
            if fixed != tok:
                self.replacement_counts[(tok, fixed)] += 1
                out.append(text[last:m.start()])
                out.append(fixed)
                last = m.end()

        out.append(text[last:])
        return "".join(out)

    def fix_chinese_and_punct(self, text: str) -> str:
        if not text:
            return text
        orig = text

        # 1. Verified Chinese OCR character corrections
        zh_rules = [
            ("有翼", "右翼"),
            ("激进困体", "激进团体"),
            ("困体", "团体"),
            ("表示态度词", "表示态度的词"),
            ("目，宗旨", "目的，宗旨"),
            ("容光焕发脸", "容光焕发的脸"),
            ("前级", "前缀"),
            ("后綴", "后缀"),
            ("王观", "主观"),
            ("表面钓", "表面的"),
        ]
        for bad, good in zh_rules:
            if bad in text:
                text = text.replace(bad, good)
                self.zh_fix_counts[f"{bad}->{good}"] += 1

        # Fix 后级 / 后缓 -> 后缀 in mnemonic/grammar contexts
        text_new = re.sub(r"(形容词|名词|动词|副词|词)?后[级缓](?=[）\)→\s]|$)", r"\1后缀", text)
        if text_new != text:
            self.zh_fix_counts["后级/后缓->后缀"] += 1
            text = text_new

        # 2. Punctuation / POS OCR quirks
        text = re.sub(r"\badi\.", "adj.", text)
        text = re.sub(r"\bad、", "adj.", text)
        text = re.sub(r"\b(adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)、", r"\1.", text)
        text = re.sub(r"([A-Za-z0-9\)])？\s*~", r"\1 / ~", text)
        text = re.sub(r"([（\(][a-zA-Z0-9\s,，]+?[）\)])\s*([a-zA-Z]+)[；;]", r"\1\2；", text)

        # 3. Clean spacing around tilde '~'
        text = re.sub(r"(?<=[A-Za-z])~", " ~", text)

        def _tilde_after(m: re.Match) -> str:
            suffix = m.group(1)
            if suffix.lower() in TILDE_INFLECTIONS:
                return "~" + suffix
            return "~ " + suffix

        text = re.sub(r"~([A-Za-z]{2,})", _tilde_after, text)

        # Collapse double spaces (preserving newlines)
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text

    def fix_headword(self, word: str) -> str:
        """Fix OCR character confusions in extracted headwords using dictionary lookup."""
        w = word.strip()
        # Normalize fullwidth parens and stray spaces inside/around them
        w = w.replace("（", "(").replace("）", ")")
        w = re.sub(r"\(\s*([A-Za-z]+)\s*\)", r"(\1)", w)
        w = re.sub(r"\s+\(", "(", w)
        w = re.sub(r"\)\s+([a-z]+)", r")\1", w)
        w = re.sub(r"\s*/\s*", "/", w)
        # Strip trailing OCR page/number debris like "imitate 11.26"
        w = re.sub(r"\s+\d+(?:\.\d+)?$", "", w).strip()

        low = w.lower()
        if low in EXACT_HEADWORD_FIXES:
            return _normalize_headword_case(EXACT_HEADWORD_FIXES[low])

        # Strip stray '」...' tail (e.g. "grind graind」v.(ground, ground)" -> "grind")
        if "」" in w:
            w = re.sub(r"\s+\S*」.*$", "", w).strip()
            low = w.lower()
            if low in EXACT_HEADWORD_FIXES:
                return _normalize_headword_case(EXACT_HEADWORD_FIXES[low])

        # Handle slash variants individually (e.g. "juagment/judgement" -> "judgment/judgement")
        if "/" in w:
            parts = [self.fix_headword(p) for p in w.split("/")]
            deduped: list[str] = []
            for p in parts:
                if p and p not in deduped:
                    deduped.append(p)
            return "/".join(deduped)

        # Skip multi-word or parenthesized variants unless obviously broken
        if "(" in w or " " in w or "-" in w or len(w) < 3:
            return _normalize_headword_case(w)
        if low in self.known:
            return _normalize_headword_case(w)
        # Try exact OCR swaps first
        ocr_cands = self._ocr_candidates(low)
        if ocr_cands:
            best = max(ocr_cands, key=lambda c: self.spell.word_frequency[c])
            if self.spell.word_frequency[best] > 0 or len(ocr_cands) == 1:
                self.replacement_counts[(w, best)] += 1
                return _normalize_headword_case(best)
        # Try deduplicating triple letters (e.g. commmon -> common)
        collapsed = re.sub(r"(.)\1\1+", r"\1\1", low)
        if collapsed != low and collapsed in self.known:
            self.replacement_counts[(w, collapsed)] += 1
            return _normalize_headword_case(collapsed)
        cand = self.spell.correction(low)
        if cand and cand != low and cand in self.known and self.spell.word_frequency[cand] >= 10:
            self.replacement_counts[(w, cand)] += 1
            return _normalize_headword_case(cand)
        return _normalize_headword_case(w)

    def clean_entry(self, entry: dict[str, str]) -> dict[str, str]:
        cleaned = dict(entry)
        # Clean Chinese & punctuation on all text fields except Word/Phonetic/Unit
        for field in ("Mnemonic", "Meaning", "Phrases", "Synonyms", "Antonyms", "Derivatives", "Notes"):
            val = cleaned.get(field, "")
            if not val:
                continue
            val = self.fix_chinese_and_punct(val)
            # Spellcheck English words in body fields (skip Mnemonic etymology fragments)
            if field in ("Meaning", "Phrases", "Synonyms", "Antonyms", "Derivatives", "Notes"):
                val = self.fix_english_in_text(val)
            cleaned[field] = val

        # Format numbered senses onto clean lines for Meaning and Phrases
        for field in ("Meaning", "Phrases"):
            val = cleaned.get(field, "")
            if not val:
                continue
            # Put ②..⑩ on their own line if preceded by punctuation/text (not already after \n)
            val = re.sub(r"(?<!\n)\s*([②③④⑤⑥⑦⑧⑨⑩])", r"\n\1", val)
            cleaned[field] = val.strip()

        # Convert all \n to <br> for native Anki HTML rendering
        for field in ("Mnemonic", "Meaning", "Phrases", "Synonyms", "Antonyms", "Derivatives", "Notes"):
            val = cleaned.get(field, "")
            if val:
                val = re.sub(r"\n+", "<br>", val.strip())
                cleaned[field] = val

        return cleaned
