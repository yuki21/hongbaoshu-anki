import argparse
import json
import re
from pathlib import Path
from typing import Any

import eng_to_ipa as ipa
import pymupdf as fitz
from PIL import Image

PDF_PATH = Path("/Users/chenyiyan/Desktop/书/2027红宝书_副本.pdf")
CACHE_DIR = Path("/Users/chenyiyan/Desktop/书/.cache")
OUT_JSON = Path("/Users/chenyiyan/Desktop/书/test_page9_output.json")

POS_TOKENS = (
    "adj.",
    "adv.",
    "conj.",
    "prep.",
    "pron.",
    "num.",
    "art.",
    "int.",
    "aux.",
    "vt.",
    "vi.",
    "n.",
    "v.",
)

TAG_NAMES = (
    "助记",
    "词性",
    "词义",
    "词组",
    "派生",
    "同义",
    "反义",
    "扩展",
    "真题例句",
    "典型考题",
    "试题分析",
)

CALLOUT_RE = re.compile(r"^(?:辨析|关联词汇|考点|表示态度.?词)")


def is_blue_tint(r: int, g: int, b: int) -> bool:
    """Detect light-blue shading used for headword banners and divider lines."""
    return (b - r >= 8) and (b >= 170) and (r >= 135) and (g >= 155)


def detect_page_layout(page: fitz.Page) -> dict[str, Any]:
    """Render a low-DPI preview to detect preview table cutoff and column split."""
    pix = page.get_pixmap(dpi=100, alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    w, h = img.size
    px = img.load()

    # 1. Detect thin blue headword bands in the left column to find first entry
    # and check for a full-width blue horizontal divider below the preview table.
    x_l0, x_l1 = int(w * 0.10), int(w * 0.48)
    left_blue_rows: list[int] = []
    for y in range(int(h * 0.06), int(h * 0.94)):
        hits = 0
        tot = 0
        for x in range(x_l0, x_l1, 3):
            if is_blue_tint(*px[x, y]):
                hits += 1
            tot += 1
        if tot and (hits / tot) >= 0.40:
            left_blue_rows.append(y)

    # Group contiguous rows into bands
    bands: list[tuple[int, int]] = []
    for y in left_blue_rows:
        if not bands or y > bands[-1][1] + 3:
            bands.append((y, y))
        else:
            bands[-1] = (bands[-1][0], y)

    thin_word_bands = [
        (a / h, b / h) for (a, b) in bands if 0.008 <= ((b - a + 1) / h) <= 0.028
    ]

    # Check for full-width preview divider lines in y in [0.22, 0.55]
    x_full0, x_full1 = int(w * 0.12), int(w * 0.88)
    full_divider_ys: list[float] = []
    for y in range(int(h * 0.22), int(h * 0.55)):
        hits = 0
        tot = 0
        for x in range(x_full0, x_full1, 4):
            r, g, b = px[x, y]
            if (b - r >= 6) and (b >= 170) and (r >= 130):
                hits += 1
            tot += 1
        if tot and (hits / tot) >= 0.65:
            full_divider_ys.append(y / h)

    # Unit start pages have a full-width blue line right above the first word banner
    # around y ~ 0.43..0.48 (or a preview table above y ~ 0.43).
    body_top_y = 0.070
    is_unit_start = False
    if full_divider_ys:
        candidate_divs = [yf for yf in full_divider_ys if yf >= 0.35]
        if candidate_divs:
            div_y = max(candidate_divs)
            if not thin_word_bands or div_y <= thin_word_bands[0][0] + 0.005:
                body_top_y = div_y + 0.004
                is_unit_start = True

    if not is_unit_start and thin_word_bands:
        if thin_word_bands[0][0] > 0.35:
            body_top_y = thin_word_bands[0][0] - 0.006
            is_unit_start = True

    # 2. Refine center column split mid_x in [0.490, 0.520] using banner outer edges.
    left_ends: list[int] = []
    right_starts: list[int] = []
    for y0_f, y1_f in thin_word_bands:
        ym = int(((y0_f + y1_f) / 2.0) * h)
        l_xs = [x for x in range(int(w * 0.45), int(w * 0.515)) if is_blue_tint(*px[x, ym])]
        if l_xs:
            left_ends.append(max(l_xs))

    # Also find right-column thin word bands for right_starts
    x_r0, x_r1 = int(w * 0.52), int(w * 0.90)
    right_blue_rows: list[int] = []
    for y in range(int(h * body_top_y), int(h * 0.94)):
        hits = sum(1 for x in range(x_r0, x_r1, 3) if is_blue_tint(*px[x, y]))
        tot = len(range(x_r0, x_r1, 3))
        if tot and (hits / tot) >= 0.40:
            right_blue_rows.append(y)
    rbands: list[tuple[int, int]] = []
    for y in right_blue_rows:
        if not rbands or y > rbands[-1][1] + 3:
            rbands.append((y, y))
        else:
            rbands[-1] = (rbands[-1][0], y)
    for a, b in rbands:
        if 0.008 <= ((b - a + 1) / h) <= 0.028:
            ym = (a + b) // 2
            r_xs = [x for x in range(int(w * 0.492), int(w * 0.56)) if is_blue_tint(*px[x, ym])]
            if r_xs:
                right_starts.append(min(r_xs))

    mid_x = 0.503
    if left_ends and right_starts:
        l_edge = sorted(left_ends)[len(left_ends) // 2]
        r_edge = sorted(right_starts)[len(right_starts) // 2]
        cand = ((l_edge + r_edge) / 2.0) / w
        if 0.490 <= cand <= 0.520:
            mid_x = round(cand, 4)

    return {
        "is_unit_start": is_unit_start,
        "body_top_y": round(body_top_y, 4),
        "body_bottom_y": 0.942,
        "left_x0": 0.075,
        "right_x1": 0.935,
        "mid_x": mid_x,
        "full_page_aspect": round(h / w, 4),
    }


def crop_columns(
    page: fitz.Page,
    layout: dict[str, Any],
    left_path: Path,
    right_path: Path,
    dpi: int = 300,
) -> dict[str, Any]:
    """Clip left and right columns with PyMuPDF and render to PNG at given DPI."""
    rect = page.rect
    w, h = rect.width, rect.height

    left_rect = fitz.Rect(
        w * layout["left_x0"],
        h * layout["body_top_y"],
        w * layout["mid_x"],
        h * layout["body_bottom_y"],
    )
    right_rect = fitz.Rect(
        w * layout["mid_x"],
        h * layout["body_top_y"],
        w * layout["right_x1"],
        h * layout["body_bottom_y"],
    )

    left_pix = page.get_pixmap(clip=left_rect, dpi=dpi, alpha=False)
    right_pix = page.get_pixmap(clip=right_rect, dpi=dpi, alpha=False)
    left_pix.save(str(left_path))
    right_pix.save(str(right_path))

    return {
        "left_rect": [round(v, 2) for v in (left_rect.x0, left_rect.y0, left_rect.x1, left_rect.y1)],
        "right_rect": [round(v, 2) for v in (right_rect.x0, right_rect.y0, right_rect.x1, right_rect.y1)],
        "left_size": [left_pix.width, left_pix.height],
        "right_size": [right_pix.width, right_pix.height],
    }


def detect_header_bands(col_img_path: Path, layout: dict[str, Any]) -> list[tuple[float, float]]:
    """Return normalized (y0, y1) bands of thin light-blue headword banners inside a cropped column."""
    img = Image.open(col_img_path).convert("RGB")
    w, h = img.size
    px = img.load()

    body_frac = layout["body_bottom_y"] - layout["body_top_y"]
    min_h_col = 0.008 / body_frac
    max_h_col = 0.028 / body_frac

    x0, x1 = int(w * 0.04), int(w * 0.96)
    blue_rows: list[int] = []
    for y in range(h):
        blue_xs = [x for x in range(x0, x1, 4) if is_blue_tint(*px[x, y])]
        tot = len(range(x0, x1, 4))
        if tot and blue_xs and (len(blue_xs) / tot) >= 0.35 and (blue_xs[-1] - blue_xs[0]) >= 0.65 * w:
            blue_rows.append(y)

    bands: list[tuple[int, int]] = []
    for y in blue_rows:
        if not bands or y > bands[-1][1] + 5:
            bands.append((y, y))
        else:
            bands[-1] = (bands[-1][0], y)

    header_bands: list[tuple[float, float]] = []
    for a, b in bands:
        frac_h = (b - a + 1) / h
        if min_h_col <= frac_h <= max_h_col:
            header_bands.append((round(a / h, 4), round(b / h, 4)))
    return header_bands


def group_ocr_lines(
    items: list[dict[str, Any]],
    header_bands: list[tuple[float, float]],
    y_tol: float = 0.009,
) -> list[dict[str, Any]]:
    """Group OCR observations into visual lines sorted top-to-bottom, left-to-right."""
    if not items:
        return []

    # Sort by vertical center
    enriched = []
    for it in items:
        yc = it["y"] + it["h"] / 2.0
        enriched.append({**it, "yc": yc})
    enriched.sort(key=lambda d: (d["yc"], d["x"]))

    lines: list[list[dict[str, Any]]] = []
    for it in enriched:
        if not lines:
            lines.append([it])
            continue
        avg_yc = sum(x["yc"] for x in lines[-1]) / len(lines[-1])
        if abs(it["yc"] - avg_yc) <= y_tol:
            lines[-1].append(it)
        else:
            lines.append([it])

    non_header_re = re.compile(
        r"^(?:[【\[\(（①②③④⑤⑥⑦⑧⑨⑩❶❷❸❹\u4e00-\u9fff]|"
        r"(?:助记|词性|词义|词组|派生|同义|反义|扩展|真题例句|典型考题|试题分析|辨析|表示态度|关联词汇|考点))"
    )

    grouped: list[dict[str, Any]] = []
    for segs in lines:
        segs.sort(key=lambda d: d["x"])
        yc = sum(s["yc"] for s in segs) / len(segs)
        # Preserve clear horizontal column gaps inside multi-column callout boxes
        joined_parts: list[str] = []
        is_hdr_band = any((y0 - 0.008) <= yc <= (y1 + 0.008) for (y0, y1) in header_bands)
        for idx, s in enumerate(segs):
            txt = s["text"].strip()
            if not txt:
                continue
            if idx > 0 and joined_parts:
                prev = segs[idx - 1]
                gap = s["x"] - (prev["x"] + prev["w"])
                if not is_hdr_band and gap >= 0.05:
                    joined_parts.append(" | " + txt)
                else:
                    joined_parts.append(" " + txt)
            else:
                joined_parts.append(txt)
        text = "".join(joined_parts)
        # Normalize common OCR punctuation quirks
        text = (
            text.replace("～", "~")
            .replace("⋯⋯•", "……")
            .replace("⋯⋯", "……")
            .replace("→→", "→")
            .replace("→›", "→")
            .replace("›", "→")
        )
        first_txt = segs[0]["text"].strip()
        is_header = (
            is_hdr_band
            and not non_header_re.match(first_txt)
            and bool(re.match(r"^[A-Za-z]", first_txt))
            and "~" not in text
            and "～" not in text
            and text.count(" ") <= 6
        )
        grouped.append(
            {
                "yc": round(yc, 4),
                "x0": round(segs[0]["x"], 4),
                "text": text,
                "segs": [{"x": round(s["x"], 4), "w": round(s["w"], 4), "text": s["text"]} for s in segs],
                "is_header": is_header,
            }
        )
    return grouped


def normalize_tag_brackets(text: str) -> str:
    """Normalize OCR-broken brackets around standard red-book section tags."""
    tag_alt = "|".join(TAG_NAMES)
    # Match [助记], 【助记], [助记】, 【词义）, etc.
    text = re.sub(rf"[【\[\(（]\s*({tag_alt})\s*[】\]\)）]", r"【\1】", text)
    # Also handle missing opening or closing bracket if a known tag sits at line start
    text = re.sub(rf"^\s*({tag_alt})\s*[】\]\)）]", r"【\1】", text)
    text = re.sub(rf"^\s*[【\[\(（]\s*({tag_alt})(?=\s|[①②③④❶❷❸❹0-9a-zA-Z\u4e00-\u9fff])", r"【\1】", text)
    return text


def clean_word_token(raw: str) -> str:
    """Clean OCR headword text while preserving slash variants and optional letters."""
    w = raw.strip()
    w = re.sub(r"[\[\]【】]+", "", w)
    w = w.strip(".,;:!?\"' ")
    # Remove trailing stray POS if stuck onto word
    w = re.sub(r"\s+(?:" + "|".join(re.escape(p) for p in POS_TOKENS) + r")$", "", w)
    return w.strip()


def normalize_ocr_brackets_and_pos(text: str) -> str:
    """Normalize fullwidth brackets and common italic POS OCR typos in header/tag text."""
    text = text.replace("［", "[").replace("］", "]").replace("」", "]")
    text = re.sub(r"\b(?:ot|ut|Ut|ct)\.", "vt.", text)
    text = re.sub(r"\boi\.", "vi.", text)
    text = re.sub(r"(?:(?<=^)|(?<=[\s❶❷❸❹\]】]))U\.", "v.", text)
    text = re.sub(r"\b(?:ado|adu)(?:\.|,|、)", "adv.", text)
    text = re.sub(r"\b(?:adi\.|adi,|ad、|ad，)", "adj.", text)
    text = re.sub(r"(?:(?<=^)|(?<=[\s❶❷❸❹\]】]))0\.", "v.", text)
    text = re.sub(r"(?:(?<=^)|(?<=[\s❶❷❸❹\]】]))几\.", "n.", text)
    text = re.sub(r"\b(adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)[、,]", r"\1.", text)
    return text


def parse_header_line(line: dict[str, Any]) -> tuple[str, str, str, str]:
    """Extract (word, ocr_ipa, banner_pos, banner_meaning) from a headword banner line."""
    segs = line.get("segs", [])
    left_segs = [s["text"].strip() for s in segs if s["x"] < 0.45 and s["text"].strip()]
    right_segs = [s["text"].strip() for s in segs if s["x"] >= 0.45 and s["text"].strip()]

    if left_segs:
        raw_word = " ".join(left_segs)
    elif segs:
        raw_word = segs[0]["text"].strip()
    else:
        raw_word = line["text"].strip()

    # Split off any IPA/POS/CJK that bled into raw_word (including OCR 'L'/'「' for '[')
    # Careful: do NOT strip Lmoin」v before fix_headword sees it unless it starts with a real word
    m_split = re.search(
        r"(?:\s+(?:[\[\［\'ˈ「]|L[\s,.\'\w]|[A-Za-z\']+」|(?=(?:adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)\.))|[\[\［\'ˈ「\u4e00-\u9fff])",
        raw_word,
    )
    overflow = ""
    if m_split:
        overflow = raw_word[m_split.start() :].strip()
        raw_word = raw_word[: m_split.start()].strip()

    word = clean_word_token(raw_word)

    right_text = normalize_ocr_brackets_and_pos(
        (overflow + " " + " ".join(right_segs)).strip() if (overflow or right_segs) else ""
    )
    if not right_text:
        full_norm = normalize_ocr_brackets_and_pos(line["text"])
        right_text = full_norm[len(word) :].strip() if full_norm.startswith(word) else full_norm

    ocr_ipa = ""
    m_bracket = re.search(r"[\[\(L]\s*([^\[\]]+?)\s*[\]\)]", right_text)
    if m_bracket and ("'" in m_bracket.group(1) or "ˈ" in m_bracket.group(1) or len(m_bracket.group(1)) >= 2):
        ocr_ipa = m_bracket.group(1).strip()
        pos_search_zone = right_text[m_bracket.end() :].strip()
    else:
        pos_search_zone = right_text

    pos_search_zone = re.sub(
        r"\b(adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)(?=\s*$|\s*[\u4e00-\u9fff/])",
        r"\1.",
        pos_search_zone,
    )
    pos_found: list[str] = []
    last_pos_end = 0
    for m_pos in re.finditer(r"(?:adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)\.", pos_search_zone):
        tok = m_pos.group(0)
        if tok not in pos_found:
            pos_found.append(tok)
        last_pos_end = m_pos.end()

    # Check if short inline Chinese definition follows POS on the banner itself
    banner_meaning = ""
    tail = pos_search_zone[last_pos_end:].strip()
    tail = re.sub(r"^[\/\s,，]+", "", tail).strip()
    if tail and re.search(r"[\u4e00-\u9fff]", tail):
        banner_meaning = tail

    return word, ocr_ipa, " / ".join(pos_found), banner_meaning


def _clean_dict_ipa_blocks(raw_dict: str) -> list[str]:
    """Extract clean BrE/AmE IPA tokens from macOS Oxford Dictionary blocks, ignoring Chinese entries."""
    pronunciations: list[str] = []
    for block in raw_dict.split(";"):
        block = block.strip()
        if not block or ("BrE" not in block and "AmE" not in block):
            continue
        m_bre = re.search(r"BrE\s+([^,;]+)", block)
        m_ame = re.search(r"AmE\s+([^,;]+)", block)
        chosen = m_bre.group(1).strip() if m_bre else (m_ame.group(1).strip() if m_ame else "")
        if not chosen:
            continue
        # Reject any block polluted by CJK, digits, or uppercase ASCII letters
        if re.search(r"[\u4e00-\u9fff0-9A-Z]", chosen):
            continue
        if chosen not in pronunciations:
            pronunciations.append(chosen)
        if len(pronunciations) >= 2:
            break
    return pronunciations


def lookup_ipa(word: str, ipa_dict: dict[str, str | None], ocr_ipa: str) -> str:
    """Resolve clean IPA across slash/paren variants via macOS Oxford Dictionary, falling back to eng_to_ipa."""
    variants: list[str] = []
    for part in word.split("/"):
        for cand in (
            part.replace("(", "").replace(")", "").strip(),
            re.sub(r"\([^)]*\)", "", part).strip(),
        ):
            if cand and cand not in variants:
                variants.append(cand)
            if cand and cand.lower() not in variants:
                variants.append(cand.lower())

    for v in variants:
        raw_dict = ipa_dict.get(v)
        if raw_dict:
            prons = _clean_dict_ipa_blocks(raw_dict)
            if prons:
                return "[" + "; ".join(prons) + "]"

    # Fallback 1: eng_to_ipa across variants
    for v in variants:
        conv = ipa.convert(v.lower())
        if conv and "*" not in conv and not re.search(r"[0-9A-Z\u4e00-\u9fff]", conv):
            return f"[{conv}]"

    # Fallback 2: OCR IPA only if clean (no CJK / digits / uppercase)
    if ocr_ipa and not re.search(r"[\u4e00-\u9fff0-9A-Z']", ocr_ipa):
        return f"[{ocr_ipa}]"
    return ""


def join_wrapped_lines(lines: list[str]) -> str:
    """Join wrapped OCR lines intelligently across Chinese and English segments."""
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
            continue
        last_ch = out[-1]
        first_ch = ln[0]
        # Handle hyphenated line breaks like "hong-\nbaoshu" -> keep or join cleanly
        if last_ch == "-" and first_ch.isalpha():
            out = out[:-1] + ln
        elif (
            ("\u4e00" <= last_ch <= "\u9fff" or last_ch in "，。；：、（）】》？！")
            and ("\u4e00" <= first_ch <= "\u9fff" or first_ch in "（【《①②③④⑤⑥⑦⑧⑨⑩")
        ):
            out += ln
        else:
            out += " " + ln
    return out


def parse_entry_body(
    word: str,
    banner_pos: str,
    ocr_ipa: str,
    body_lines: list[dict[str, Any]],
    ipa_dict: dict[str, str | None],
    unit_name: str,
    banner_meaning: str = "",
) -> dict[str, Any]:
    """Parse normalized body lines of one word entry into structured fields."""
    pos_list: list[str] = []
    if banner_pos:
        for p in banner_pos.split(" / "):
            if p and p not in pos_list:
                pos_list.append(p)

    sections: list[tuple[str, list[str]]] = []
    current_tag = "Meaning"
    current_buf: list[str] = []
    in_callout = False
    callout_buf: list[str] = []

    def flush_current():
        nonlocal current_buf
        if current_buf:
            sections.append((current_tag, current_buf))
            current_buf = []

    def flush_callout():
        nonlocal callout_buf, in_callout
        if callout_buf:
            sections.append(("Notes", callout_buf))
            callout_buf = []
        in_callout = False

    tag_splitter = re.compile(r"(【(?:" + "|".join(TAG_NAMES) + r")】)")

    for ln_obj in body_lines:
        raw_txt = normalize_tag_brackets(ln_obj["text"])
        if not raw_txt:
            continue

        # Check if a callout box starts on this line
        is_callout_start = bool(CALLOUT_RE.match(raw_txt))
        has_std_tag = bool(tag_splitter.search(raw_txt))

        if is_callout_start and not has_std_tag:
            flush_current()
            flush_callout()
            in_callout = True
            callout_buf.append(raw_txt)
            continue

        if in_callout:
            if has_std_tag:
                flush_callout()
            else:
                callout_buf.append(raw_txt)
                continue

        # Split line if a standard tag appears (normally at start, occasionally mid-line)
        parts = tag_splitter.split(raw_txt)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            m_tag = re.fullmatch(r"【(" + "|".join(TAG_NAMES) + r")】", part)
            if m_tag:
                flush_current()
                current_tag = m_tag.group(1)
            else:
                # If OCR missed 【词义】 after 【助记】 next to an illustration,
                # detect transition by numbered sense or English example sentence with '~'
                if current_tag == "助记" and (
                    re.match(r"^[①②③④⑤]", part)
                    or (len(current_buf) >= 1 and ("~" in part or re.search(r"[A-Z][a-z]+\s+[a-z]+\s+[a-z]+", part)))
                ):
                    flush_current()
                    current_tag = "词义"
                current_buf.append(part)

    flush_current()
    flush_callout()

    mnemonic_parts: list[str] = []
    meaning_parts: list[str] = []
    phrases_parts: list[str] = []
    synonyms_parts: list[str] = []
    antonyms_parts: list[str] = []
    derivatives_parts: list[str] = []
    examples_parts: list[str] = []
    notes_parts: list[str] = []

    # Build per-POS dictionary IPA list if available (e.g. object: ["ˈɒbdʒɪkt", "əbˈdʒɛkt"])
    dict_ipas: list[str] = []
    for part in word.split("/"):
        k = part.replace("(", "").replace(")", "").strip()
        raw_d = ipa_dict.get(k) or ipa_dict.get(k.lower()) or ""
        if raw_d:
            dict_ipas = _clean_dict_ipa_blocks(raw_d)
            if dict_ipas:
                break

    pos_ipa_idx = 0
    for tag, lines in sections:
        joined = join_wrapped_lines(lines)
        if not joined:
            continue
        if tag == "助记":
            mnemonic_parts.append(joined)
        elif tag == "词性":
            cleaned_pos_line = joined.replace("［", "[").replace("］", "]").replace("」", "]")
            cleaned_pos_line = (
                cleaned_pos_line.replace("①", "❶").replace("②", "❷").replace("③", "❸").replace("④", "❹")
            )
            cleaned_pos_line = re.sub(r"^(?:[01UO])\.?(?=\s*[a-zA-Z\[几])", "❶ ", cleaned_pos_line)
            cleaned_pos_line = re.sub(r"([❶❷❸❹])(?=\S)", r"\1 ", cleaned_pos_line)
            cleaned_pos_line = normalize_ocr_brackets_and_pos(cleaned_pos_line)
            cleaned_pos_line = re.sub(
                r"\b(adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)$", r"\1.", cleaned_pos_line.strip()
            )
            # Replace garbled OCR IPA inside 【词性】❶ [...] with clean dictionary IPA if matched
            m_pos_ipa = re.search(r"[\[\(L]\s*[^\[\]]+?\s*[\]\)]", cleaned_pos_line)
            if m_pos_ipa and dict_ipas:
                ipa_for_pos = dict_ipas[min(pos_ipa_idx, len(dict_ipas) - 1)]
                cleaned_pos_line = (
                    cleaned_pos_line[: m_pos_ipa.start()]
                    + f"[{ipa_for_pos}] "
                    + cleaned_pos_line[m_pos_ipa.end() :].lstrip()
                )
            pos_ipa_idx += 1
            # Extract POS token (e.g. "❶ adj." or "❶ [ˈɒbdʒɪkt] n.")
            for tok in re.findall(r"(?:adj|adv|conj|prep|pron|num|art|int|aux|vt|vi|n|v)\.", cleaned_pos_line):
                if tok not in pos_list:
                    pos_list.append(tok)
            meaning_parts.append(f"【词性】{cleaned_pos_line}")
        elif tag in ("词义", "Meaning"):
            meaning_parts.append(joined)
        elif tag == "词组":
            phrases_parts.append(joined)
        elif tag == "同义":
            synonyms_parts.append(joined)
        elif tag == "反义":
            antonyms_parts.append(joined)
        elif tag in ("派生", "扩展"):
            deriv_txt = normalize_ocr_brackets_and_pos(joined)
            m_deriv = re.match(r"^([A-Za-z\-]+)\s*\[[^\]]+\](.*)$", deriv_txt)
            if m_deriv:
                d_word, d_rest = m_deriv.group(1), m_deriv.group(2)
                d_ipa = lookup_ipa(d_word, ipa_dict, "")
                if d_ipa:
                    deriv_txt = f"{d_word} {d_ipa}{d_rest}"
            derivatives_parts.append(f"[{tag}] {deriv_txt}")
        elif tag in ("真题例句", "典型考题", "试题分析"):
            examples_parts.append(f"【{tag}】{joined}")
        elif tag == "Notes":
            # Keep newline-separated lines inside Notes when multi-column box has pipes
            notes_parts.append("\n".join(lines) if any(" | " in l for l in lines) else joined)

    # Combine Meaning cleanly: prepend inline banner_meaning if body has no 词义
    if banner_meaning and not any(m for m in meaning_parts):
        meaning_parts.insert(0, banner_meaning)
    meaning_text = "\n".join(meaning_parts)
    if examples_parts:
        meaning_text = (meaning_text + "\n" + "\n".join(examples_parts)).strip()

    return {
        "Word": word,
        "Phonetic": lookup_ipa(word, ipa_dict, ocr_ipa),
        "POS": " / ".join(pos_list),
        "Mnemonic": "\n".join(mnemonic_parts),
        "Meaning": meaning_text,
        "Phrases": "\n".join(phrases_parts),
        "Synonyms": "\n".join(synonyms_parts),
        "Antonyms": "\n".join(antonyms_parts),
        "Derivatives": "\n".join(derivatives_parts),
        "Notes": "\n".join(notes_parts),
        "Unit": unit_name,
    }


def parse_page_stream(
    left_ocr: list[dict[str, Any]],
    right_ocr: list[dict[str, Any]],
    left_bands: list[tuple[float, float]],
    right_bands: list[tuple[float, float]],
    ipa_dict: dict[str, str | None],
    unit_name: str = "必考词 Unit 1",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Merge left and right column OCR streams and parse into word records."""
    left_lines = group_ocr_lines(left_ocr, left_bands)
    right_lines = group_ocr_lines(right_ocr, right_bands)
    stream = left_lines + right_lines

    entries: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    cur_header: dict[str, Any] | None = None
    cur_body: list[dict[str, Any]] = []

    for ln in stream:
        if ln["is_header"]:
            if cur_header is not None:
                entries.append((cur_header, cur_body))
            cur_header = ln
            cur_body = []
        else:
            if cur_header is not None:
                cur_body.append(ln)

    if cur_header is not None:
        entries.append((cur_header, cur_body))

    results = []
    for hdr, body in entries[:limit]:
        word, ocr_ipa, banner_pos, banner_meaning = parse_header_line(hdr)
        results.append(parse_entry_body(word, banner_pos, ocr_ipa, body, ipa_dict, unit_name, banner_meaning))
    return results


def main():
    parser = argparse.ArgumentParser(description="Step 1 test script for PDF Page 9 (Book Page 1)")
    parser.add_argument("--page", type=int, default=8, help="0-indexed PDF page number (default: 8 = PDF Page 9)")
    parser.add_argument("--dpi", type=int, default=300, help="Render DPI for column crops (default: 300)")
    parser.add_argument("--render-only", action="store_true", help="Only crop and render left/right columns")
    parser.add_argument("--parse-only", action="store_true", help="Parse pre-generated OCR and IPA JSON")
    parser.add_argument("--ocr-json", type=Path, default=CACHE_DIR / "p9_ocr.json")
    parser.add_argument("--ipa-json", type=Path, default=CACHE_DIR / "p9_ipa.json")
    args = parser.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    left_img = CACHE_DIR / "p9_left.png"
    right_img = CACHE_DIR / "p9_right.png"
    layout_path = CACHE_DIR / "p9_layout.json"

    if args.render_only or not args.parse_only:
        doc = fitz.open(str(PDF_PATH))
        page = doc[args.page]
        layout = detect_page_layout(page)
        crop_info = crop_columns(page, layout, left_img, right_img, dpi=args.dpi)
        layout.update(crop_info)
        layout["left_bands"] = detect_header_bands(left_img, layout)
        layout["right_bands"] = detect_header_bands(right_img, layout)
        layout_path.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.render_only:
            print(json.dumps(layout, ensure_ascii=False, indent=2))
            return

    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    ocr_data = json.loads(args.ocr_json.read_text(encoding="utf-8"))
    ipa_data = json.loads(args.ipa_json.read_text(encoding="utf-8")) if args.ipa_json.exists() else {}

    left_ocr = ocr_data[str(left_img)]
    right_ocr = ocr_data[str(right_img)]
    words = parse_page_stream(
        left_ocr,
        right_ocr,
        [tuple(b) for b in layout["left_bands"]],
        [tuple(b) for b in layout["right_bands"]],
        ipa_data,
        unit_name="必考词 Unit 1",
        limit=5,
    )
    OUT_JSON.write_text(json.dumps(words, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(words, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
