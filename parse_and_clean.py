import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import eng_to_ipa as ipa

from clean_ocr import OCRCleaner
from test_page_parse import (
    POS_TOKENS,
    TAG_NAMES,
    clean_word_token,
    group_ocr_lines,
    join_wrapped_lines,
    lookup_ipa,
    normalize_ocr_brackets_and_pos,
    normalize_tag_brackets,
    parse_entry_body,
    parse_header_line,
)

CACHE_DIR = Path("/Users/chenyiyan/Desktop/书/.cache")
PAGES_DIR = CACHE_DIR / "pages"
OCR_DIR = CACHE_DIR / "ocr"
ALL_WORDS_TXT = CACHE_DIR / "all_words.txt"
ALL_IPA_JSON = CACHE_DIR / "all_ipa.json"
RAW_ENTRIES_JSON = CACHE_DIR / "raw_entries.json"
VOCAB_FULL_JSON = Path("/Users/chenyiyan/Desktop/书/vocabulary_full.json")
REPORT_JSON = CACHE_DIR / "parse_report.json"

WATERMARK_RE = re.compile(r"(?:配套课程|公众号|有机研|永久联系|4550060|hongbaoshu)")


def filter_noise_fragments(items: list[dict[str, Any]], mode: str = "detailed") -> list[dict[str, Any]]:
    """Remove watermarks and right-margin unit tab numbers from column OCR items."""
    out: list[dict[str, Any]] = []
    for it in items:
        txt = it["text"].strip()
        if not txt:
            continue
        if WATERMARK_RE.search(txt):
            continue
        # Unit tab badge (1..31) in far right margin of right column
        if it["x"] > 0.87 and re.fullmatch(r"\d{1,2}", txt):
            continue
        # Stray page number near very bottom
        if it["y"] > 0.965 and re.fullmatch(r"[·•\-]?\s*\d{1,3}\s*[·•\-]?", txt):
            continue
        out.append(it)
    return out


def parse_unit_number(pno: int, default_num: int) -> int:
    unit_ocr_path = OCR_DIR / f"p{pno:03d}_unit.json"
    if not unit_ocr_path.exists():
        return default_num
    items = json.loads(unit_ocr_path.read_text(encoding="utf-8"))
    joined = " ".join(it["text"] for it in items)
    m = re.search(r"Unit\s*(\d+)", joined, re.IGNORECASE)
    if m:
        return int(m.group(1))
    return default_num


def split_compact_entries(col_items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group compact Unit 31 column lines into individual word entries."""
    lines = group_ocr_lines(col_items, header_bands=[], y_tol=0.0065)
    if not lines:
        return []

    # Flush-left headword lines sit near the left margin of the column
    xs = sorted(ln["x0"] for ln in lines if ln["x0"] < 0.15)
    base_x = xs[min(len(xs) // 5, len(xs) - 1)] if xs else 0.02

    entries: list[list[dict[str, Any]]] = []
    headword_start_re = re.compile(r"^[A-Za-z][A-Za-z0-9\-\(\)/'\.\s]{0,42}?(?:\s*[\[\［ˈ']|$)")

    for ln in lines:
        txt = ln["text"].strip()
        if not txt:
            continue
        # Exclude section subtitle if any slipped in
        if "简单基础词" in txt:
            continue

        is_flush_left = ln["x0"] <= base_x + 0.032
        # Must start with English letter and contain any bracket ('[' or ']') or be a multi-variant slash headword
        # Do NOT split wrapped IPA continuation line like "L'spauksmən /...] n. 发言人" onto a new entry
        is_wrapped_ipa_line = bool(re.match(r"^(?:[\[\「']|L[\'ˈ,])", txt))
        has_ipa_bracket = any(ch in txt for ch in ("[", "［", "「", "]", "］", "」"))
        is_multi_variant_head = "/" in txt and all(c.isalpha() or c in "/-() " for c in txt[:25])

        if entries and is_wrapped_ipa_line:
            entries[-1].append(ln)
        elif entries and is_flush_left and (has_ipa_bracket or is_multi_variant_head) and re.match(r"^[A-Za-z]", txt):
            entries.append([ln])
        elif not entries and re.match(r"^[A-Za-z]", txt):
            entries.append([ln])
        else:
            if entries:
                entries[-1].append(ln)
    return entries


def parse_compact_entry(lines: list[dict[str, Any]], unit_name: str) -> dict[str, Any] | None:
    joined = join_wrapped_lines([ln["text"] for ln in lines])
    joined = joined.replace("（", "(").replace("）", ")")
    joined = normalize_ocr_brackets_and_pos(joined)

    # 1. Standard [...] or OCR 'L'/'「' before IPA + closing ']'
    m_brk = re.match(
        r"^([A-Za-z][A-Za-z0-9\-\(\)/'\.\s]{0,48}?)\s*(?:[\[\「]|L(?=[,'\.\sˈa-zA-Z]))([^\]\」]{1,95})[\]\」](.*)$",
        joined,
    )
    if m_brk:
        raw_word = m_brk.group(1).strip()
        ocr_ipa = m_brk.group(2).strip()
        rest = m_brk.group(3).strip()
    else:
        # 2. Missing opening '[' with closing ']' (e.g. "because br'koz] core.因为")
        m_close = re.match(r"^([A-Za-z][A-Za-z0-9\-\(\)/\.]{1,35}?)(?:\s+|(?=['ˈ]))([^\]\s][^\]\n]{1,50})\](.*)$", joined)
        if m_close:
            raw_word = m_close.group(1).strip()
            ocr_ipa = m_close.group(2).strip()
            rest = m_close.group(3).strip()
        else:
            m_l = re.search(r"\s+L[\'ˈa-z]", joined)
            m_pos = re.search(r"\b(?:adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)\.", joined)
            if m_l and (not m_pos or m_l.start() < m_pos.start()):
                raw_word = joined[: m_l.start()].strip()
                ocr_ipa = ""
                rest = joined[m_pos.start() :].strip() if m_pos else ""
            elif m_pos:
                raw_word = joined[: m_pos.start()].strip()
                ocr_ipa = ""
                rest = joined[m_pos.start() :].strip()
            else:
                return None

    # Strip any lingering OCR IPA tail attached to raw_word when '[' was read as "'" or "L,"/"l,"
    raw_word = re.sub(r"(?:\s+'|\s+[Ll],|(?<=\))')[^\]\u4e00-\u9fff]*$", "", raw_word).strip()

    # Clean compact POS OCR quirks in rest
    rest = re.sub(r"\bcore\.", "conj.", rest)
    rest = re.sub(r"\bc\.(?=/n\.)", "v.", rest)
    rest = re.sub(r"(?:^|(?<=[\s/／]))m\.", "n.", rest)
    rest = re.sub(r"(?:^|(?<=[\s/／]))心\.", "v.", rest)
    rest = normalize_ocr_brackets_and_pos(rest)

    word = clean_word_token(raw_word)
    if not word or not re.search(r"[A-Za-z]", word):
        return None

    pos_found: list[str] = []
    for tok in re.findall(r"(?:adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)\.", rest):
        if tok not in pos_found:
            pos_found.append(tok)

    return {
        "mode": "compact",
        "word": word,
        "banner_pos": " / ".join(pos_found),
        "ocr_ipa": ocr_ipa,
        "compact_meaning": rest,
        "body_lines": [],
        "unit_name": unit_name,
        "pdf_page": lines[0].get("pdf_page", 0),
    }


def extract_raw_entries() -> list[dict[str, Any]]:
    """Pass 1: Stream all 405 pages into raw entry records (before IPA lookup & cleaning)."""
    raw_entries: list[dict[str, Any]] = []

    bikaoci_unit = 0
    jichuci_unit = 0

    cur_unit_name = ""
    cur_header: dict[str, Any] | None = None
    cur_body: list[dict[str, Any]] = []
    cur_page = 0

    def flush_detailed():
        nonlocal cur_header, cur_body
        if cur_header is not None:
            word, ocr_ipa, banner_pos, banner_meaning = parse_header_line(cur_header)
            if word and re.search(r"[A-Za-z]", word):
                raw_entries.append(
                    {
                        "mode": "detailed",
                        "word": word,
                        "banner_pos": banner_pos,
                        "banner_meaning": banner_meaning,
                        "ocr_ipa": ocr_ipa,
                        "body_lines": cur_body,
                        "unit_name": cur_unit_name,
                        "pdf_page": cur_page,
                    }
                )
        cur_header = None
        cur_body = []

    # 1. Detailed pages: pno 8..404 (PDF p.9..405)
    for pno in range(8, 405):
        layout = json.loads((PAGES_DIR / f"p{pno:03d}_layout.json").read_text(encoding="utf-8"))
        section = layout["section"]

        if layout.get("is_unit_start"):
            flush_detailed()
            if section == "必考词":
                bikaoci_unit += 1
                u_num = parse_unit_number(pno, bikaoci_unit)
                bikaoci_unit = u_num
                cur_unit_name = f"必考词 Unit {u_num}"
            else:
                jichuci_unit += 1
                u_num = parse_unit_number(pno, jichuci_unit)
                jichuci_unit = u_num
                cur_unit_name = f"基础词 Unit {u_num}"

        left_items = filter_noise_fragments(
            json.loads((OCR_DIR / f"p{pno:03d}_left.json").read_text(encoding="utf-8"))
        )
        right_items = filter_noise_fragments(
            json.loads((OCR_DIR / f"p{pno:03d}_right.json").read_text(encoding="utf-8"))
        )

        left_lines = group_ocr_lines(left_items, [tuple(b) for b in layout["left_bands"]])
        right_lines = group_ocr_lines(right_items, [tuple(b) for b in layout["right_bands"]])

        for ln in left_lines + right_lines:
            if ln["is_header"]:
                flush_detailed()
                cur_header = ln
                cur_body = []
                cur_page = layout["pdf_page"]
            else:
                if cur_header is not None:
                    cur_body.append(ln)

    flush_detailed()

    # 2. Compact Unit 31 pages: pno 405..412 (PDF p.406..413)
    unit31_name = "基础词 Unit 31"
    for pno in range(405, 413):
        left_items = filter_noise_fragments(
            json.loads((OCR_DIR / f"p{pno:03d}_left.json").read_text(encoding="utf-8")),
            mode="compact",
        )
        right_items = filter_noise_fragments(
            json.loads((OCR_DIR / f"p{pno:03d}_right.json").read_text(encoding="utf-8")),
            mode="compact",
        )
        for col_items in (left_items, right_items):
            for entry_lines in split_compact_entries(col_items):
                for ln in entry_lines:
                    ln["pdf_page"] = pno + 1
                parsed = parse_compact_entry(entry_lines, unit31_name)
                if parsed:
                    raw_entries.append(parsed)

    return raw_entries


def collect_lookup_words(raw_entries: list[dict[str, Any]]) -> list[str]:
    cleaner = OCRCleaner()
    words: set[str] = {"fan", "dear"}
    for ent in raw_entries:
        for w in (ent["word"], cleaner.fix_headword(ent["word"])):
            for part in re.split(r"[/,;]+", w):
                for clean in (
                    part.replace("(", "").replace(")", "").strip(),
                    re.sub(r"\([^)]*\)", "", part).strip(),
                ):
                    if clean and re.search(r"[A-Za-z]", clean):
                        words.add(clean)
                        words.add(clean.lower())
        for ln in ent.get("body_lines", []):
            txt = normalize_tag_brackets(ln["text"])
            if "【派生】" in txt or "【扩展】" in txt:
                m = re.search(r"【(?:派生|扩展)】\s*([A-Za-z\-]+)", txt)
                if m:
                    words.add(m.group(1))
                    words.add(m.group(1).lower())
    return sorted(words)


def build_final_vocab(raw_entries: list[dict[str, Any]], ipa_dict: dict[str, str | None]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    # Build whitelist words from all extracted headwords & derivatives
    extra_words = collect_lookup_words(raw_entries)
    cleaner = OCRCleaner(extra_words=extra_words)

    parsed_records: list[dict[str, Any]] = []
    for ent in raw_entries:
        fixed_word = cleaner.fix_headword(ent["word"])
        if ent["mode"] == "detailed":
            rec = parse_entry_body(
                fixed_word,
                ent["banner_pos"],
                ent["ocr_ipa"],
                ent["body_lines"],
                ipa_dict,
                ent["unit_name"],
                banner_meaning=ent.get("banner_meaning", ""),
            )
        else:
            rec = {
                "Word": fixed_word,
                "Phonetic": lookup_ipa(fixed_word, ipa_dict, ent["ocr_ipa"]),
                "POS": ent["banner_pos"],
                "Mnemonic": "",
                "Meaning": ent["compact_meaning"],
                "Phrases": "",
                "Synonyms": "",
                "Antonyms": "",
                "Derivatives": "",
                "Notes": "",
                "Unit": ent["unit_name"],
            }

        cleaned = cleaner.clean_entry(rec)
        # Strip stray page-footer inspirational quote lines that leaked at top of a few entries
        if cleaned["Meaning"]:
            quote_re = re.compile(
                r"(?:Human is the an The purpose of his life|There is only one word|Arrogance, jealousy and greed are three|To tolerate is painful but the fruit|"
                r"（(?:Italy|Britain|USA|France|Germany|Russia|Greece|Spain)）.*(?:—|-)\s*[［\[])"
            )
            kept_segs = [seg for seg in cleaned["Meaning"].split("<br>") if seg and not quote_re.search(seg)]
            cleaned["Meaning"] = "<br>".join(kept_segs)
        # Context-verified OCR headword fixes where visual 'f'/'d' collided with another word
        if cleaned["Unit"] == "必考词 Unit 4" and cleaned["Word"] == "tan" and "扇子" in cleaned["Meaning"]:
            cleaned["Word"] = "fan"
            cleaned["Phonetic"] = lookup_ipa("fan", ipa_dict, "")
        elif cleaned["Unit"] == "基础词 Unit 31" and cleaned["Word"] == "int" and "哎呀" in cleaned["Meaning"]:
            cleaned["Word"] = "dear"
            cleaned["Phonetic"] = lookup_ipa("dear", ipa_dict, "")
        # Skip degenerate noise records with no meaning and very short non-word token
        if not cleaned["Meaning"] and not cleaned["Mnemonic"] and len(cleaned["Word"]) <= 2:
            continue
        parsed_records.append(cleaned)

    # Deduplicate exact (Unit, Word) collisions while keeping the richer entry
    dedup_map: dict[tuple[str, str], int] = {}
    final_records: list[dict[str, Any]] = []
    dup_count = 0
    for rec in parsed_records:
        key = (rec["Unit"], rec["Word"].lower())
        if key not in dedup_map:
            dedup_map[key] = len(final_records)
            final_records.append(rec)
        else:
            dup_count += 1
            idx = dedup_map[key]
            if len(rec["Meaning"]) > len(final_records[idx]["Meaning"]):
                final_records[idx] = rec

    unit_counts = Counter(r["Unit"] for r in final_records)
    report = {
        "total_words": len(final_records),
        "duplicates_merged": dup_count,
        "bikaoci_words": sum(1 for r in final_records if r["Unit"].startswith("必考词")),
        "jichuci_words": sum(1 for r in final_records if r["Unit"].startswith("基础词")),
        "units_total": len(unit_counts),
        "missing_phonetic": sum(1 for r in final_records if not r["Phonetic"]),
        "empty_meaning": sum(1 for r in final_records if not r["Meaning"]),
        "spellcheck_total_fixes": sum(cleaner.replacement_counts.values()),
        "spellcheck_top30": [
            {"from": k[0], "to": k[1], "count": v}
            for k, v in cleaner.replacement_counts.most_common(30)
        ],
        "zh_fix_counts": dict(cleaner.zh_fix_counts),
        "unit_counts": dict(sorted(unit_counts.items())),
    }
    return final_records, report


def main():
    parser = argparse.ArgumentParser(description="Parse all OCR pages, attach IPA, clean OCR, and export JSON")
    parser.add_argument("--pass1", action="store_true", help="Extract raw entries and write all_words.txt")
    parser.add_argument("--pass2", action="store_true", help="Load all_ipa.json, clean entries, and write vocabulary_full.json")
    args = parser.parse_args()

    if args.pass1 or (not args.pass1 and not args.pass2):
        raw = extract_raw_entries()
        RAW_ENTRIES_JSON.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        words = collect_lookup_words(raw)
        ALL_WORDS_TXT.write_text("\n".join(words) + "\n", encoding="utf-8")
        print(f"Pass 1 complete: {len(raw)} raw entries, {len(words)} unique lookup words -> {ALL_WORDS_TXT}")
        if args.pass1:
            return

    raw = json.loads(RAW_ENTRIES_JSON.read_text(encoding="utf-8"))
    ipa_dict = json.loads(ALL_IPA_JSON.read_text(encoding="utf-8")) if ALL_IPA_JSON.exists() else {}
    final_records, report = build_final_vocab(raw, ipa_dict)

    VOCAB_FULL_JSON.write_text(json.dumps(final_records, ensure_ascii=False, indent=2), encoding="utf-8")
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
