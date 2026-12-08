import json
import re
import zlib
from pathlib import Path

import genanki

VOCAB_JSON = Path("/Users/chenyiyan/Desktop/书/vocabulary_full.json")
AUDIO_MAP_PATH = Path("/Users/chenyiyan/Desktop/书/.cache/audio_map.json")
AUDIO_DIR = Path("/Users/chenyiyan/Desktop/书/.cache/audio")
OUT_APKG = Path("/Users/chenyiyan/Desktop/书/vocabulary.apkg")

MODEL_ID = 1743806993

CARD_CSS = """
:root {
  --bg: #f8fafc;
  --card-bg: #ffffff;
  --text: #1e293b;
  --muted: #64748b;
  --border: #e2e8f0;
  --accent: #2563eb;
  --accent-soft: #eff6ff;
  --mnemonic-bg: #f0fdf4;
  --mnemonic-border: #22c55e;
  --mnemonic-title: #15803d;
  --tag-bg: #f1f5f9;
  --tag-text: #475569;
  --note-bg: #fffbeb;
  --note-border: #f59e0b;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f172a;
    --card-bg: #1e293b;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --border: #334155;
    --accent: #60a5fa;
    --accent-soft: #1e3a5f;
    --mnemonic-bg: #142920;
    --mnemonic-border: #34d399;
    --mnemonic-title: #6ee7b7;
    --tag-bg: #273449;
    --tag-text: #cbd5e1;
    --note-bg: #2a2212;
    --note-border: #fbbf24;
  }
}

.nightMode, .night_mode {
  --bg: #0f172a;
  --card-bg: #1e293b;
  --text: #f1f5f9;
  --muted: #94a3b8;
  --border: #334155;
  --accent: #60a5fa;
  --accent-soft: #1e3a5f;
  --mnemonic-bg: #142920;
  --mnemonic-border: #34d399;
  --mnemonic-title: #6ee7b7;
  --tag-bg: #273449;
  --tag-text: #cbd5e1;
  --note-bg: #2a2212;
  --note-border: #fbbf24;
}

.card {
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif;
  font-size: 16px;
  line-height: 1.65;
  color: var(--text);
  background-color: var(--bg);
  margin: 0;
  padding: 18px 14px;
  text-align: left;
}

.container {
  max-width: 680px;
  margin: 0 auto;
  background-color: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 22px 24px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.06);
}

.front-header {
  text-align: center;
  padding: 10px 0 6px;
}

.unit-badge {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: var(--accent);
  background-color: var(--accent-soft);
  padding: 3px 10px;
  border-radius: 999px;
  margin-bottom: 12px;
  letter-spacing: 0.3px;
}

.word-title {
  font-size: 34px;
  font-weight: 700;
  letter-spacing: -0.4px;
  color: var(--text);
  margin: 4px 0 8px;
}

.meta-row {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.phonetic {
  font-family: "Lucida Sans Unicode", "Arial Unicode MS", -apple-system, sans-serif;
  font-size: 17px;
  color: var(--muted);
}

.pos-pill {
  font-size: 13px;
  font-weight: 600;
  font-style: italic;
  color: var(--tag-text);
  background-color: var(--tag-bg);
  padding: 2px 8px;
  border-radius: 6px;
}

.audio-box {
  margin-top: 8px;
}

hr.divider {
  border: none;
  border-top: 1px solid var(--border);
  margin: 18px 0;
}

.mnemonic-box {
  background-color: var(--mnemonic-bg);
  border-left: 4px solid var(--mnemonic-border);
  border-radius: 8px;
  padding: 11px 14px;
  margin-bottom: 16px;
  font-size: 15px;
}

.section-label {
  display: inline-block;
  font-size: 12px;
  font-weight: 700;
  color: var(--accent);
  background-color: var(--accent-soft);
  padding: 1px 7px;
  border-radius: 5px;
  margin-right: 6px;
  vertical-align: 1px;
}

.mnemonic-box .section-label {
  color: var(--mnemonic-title);
  background-color: rgba(34, 197, 94, 0.14);
}

.block {
  margin-bottom: 14px;
}

.meaning-body {
  font-size: 16px;
}

.example {
  color: var(--muted);
  font-size: 14.5px;
}

.sub-box {
  background-color: var(--tag-bg);
  border-radius: 8px;
  padding: 10px 13px;
  margin-bottom: 10px;
  font-size: 14.5px;
}

.notes-box {
  background-color: var(--note-bg);
  border-left: 4px solid var(--note-border);
  border-radius: 8px;
  padding: 10px 13px;
  margin-top: 10px;
  font-size: 14px;
  color: var(--text);
}
"""

FRONT_TEMPLATE = """
<div class="container">
  <div class="front-header">
    <div class="unit-badge">{{Unit}}</div>
    <div class="word-title">{{Word}}</div>
    <div class="meta-row">
      {{#Phonetic}}<span class="phonetic">{{Phonetic}}</span>{{/Phonetic}}
      {{#POS}}<span class="pos-pill">{{POS}}</span>{{/POS}}
    </div>
    {{#Audio}}<div class="audio-box">{{Audio}}</div>{{/Audio}}
  </div>
</div>
"""

BACK_TEMPLATE = """
<div class="container">
  <div class="front-header">
    <div class="unit-badge">{{Unit}}</div>
    <div class="word-title">{{Word}}</div>
    <div class="meta-row">
      {{#Phonetic}}<span class="phonetic">{{Phonetic}}</span>{{/Phonetic}}
      {{#POS}}<span class="pos-pill">{{POS}}</span>{{/POS}}
    </div>
    {{#Audio}}<div class="audio-box">{{Audio}}</div>{{/Audio}}
  </div>

  <hr class="divider">

  {{#Mnemonic}}
  <div class="mnemonic-box">
    <span class="section-label">助记</span>{{Mnemonic}}
  </div>
  {{/Mnemonic}}

  {{#Meaning}}
  <div class="block meaning-body">
    <span class="section-label">词义</span><br>{{Meaning}}
  </div>
  {{/Meaning}}

  {{#Phrases}}
  <div class="sub-box">
    <span class="section-label">词组</span>{{Phrases}}
  </div>
  {{/Phrases}}

  {{#Synonyms}}
  <div class="sub-box">
    <span class="section-label">同义</span>{{Synonyms}}
  </div>
  {{/Synonyms}}

  {{#Antonyms}}
  <div class="sub-box">
    <span class="section-label">反义</span>{{Antonyms}}
  </div>
  {{/Antonyms}}

  {{#Derivatives}}
  <div class="sub-box">
    <span class="section-label">派生</span>{{Derivatives}}
  </div>
  {{/Derivatives}}

  {{#Notes}}
  <div class="notes-box">
    <span class="section-label">辨析 / 笔记</span><br>{{Notes}}
  </div>
  {{/Notes}}
</div>
"""


def style_meaning_examples(meaning_html: str) -> str:
    """Wrap example sentences after '：' inside Meaning with <span class='example'>."""
    if not meaning_html:
        return ""
    styled_lines: list[str] = []
    for line in meaning_html.split("<br>"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("【词性】"):
            styled_lines.append(f"<strong>{s}</strong>")
        elif s.startswith(("【真题例句】", "【典型考题】", "【试题分析】")):
            m = re.match(r"^(【[^】]+】)(.*)$", s)
            if m:
                styled_lines.append(f'{m.group(1)}<span class="example">{m.group(2)}</span>')
            else:
                styled_lines.append(s)
        elif "：" in s:
            idx = s.index("：")
            head = s[: idx + 1]
            tail = s[idx + 1 :]
            # Only mute if tail contains English words (actual example)
            if re.search(r"[A-Za-z~]{2,}", tail):
                styled_lines.append(f'{head}<span class="example">{tail}</span>')
            else:
                styled_lines.append(s)
        else:
            styled_lines.append(s)
    return "<br>".join(styled_lines)


def make_deck_name(unit_str: str, deck_prefix: str = "2027红宝书考研词汇", include_section: bool = True) -> str:
    # e.g. "必考词 Unit 1" -> "2027红宝书必考词::Unit 01" (when include_section=False)
    m = re.match(r"^(.+?)\s+Unit\s+(\d+)$", unit_str.strip())
    if m:
        sec, num = m.group(1), int(m.group(2))
        if include_section:
            return f"{deck_prefix}::{sec}::Unit {num:02d}"
        return f"{deck_prefix}::Unit {num:02d}"
    return f"{deck_prefix}::{unit_str.strip()}"


def deterministic_id(name: str) -> int:
    return 1000000000 + (zlib.crc32(name.encode("utf-8")) & 0x7FFFFFFF)


def export_package(
    entries: list[dict],
    audio_map: dict[str, str],
    model: genanki.Model,
    out_path: Path,
    deck_prefix: str,
    include_section: bool,
) -> tuple[int, int, int, float]:
    decks: dict[str, genanki.Deck] = {}
    media_files: list[str] = []
    seen_media: set[str] = set()
    notes_added = 0

    for entry in entries:
        deck_name = make_deck_name(entry["Unit"], deck_prefix=deck_prefix, include_section=include_section)
        if deck_name not in decks:
            decks[deck_name] = genanki.Deck(deterministic_id(deck_name), deck_name)

        word = entry["Word"]
        audio_field = ""
        fname = audio_map.get(word)
        if fname:
            fpath = AUDIO_DIR / fname
            if fpath.exists() and fpath.stat().st_size > 1000:
                audio_field = f"[sound:{fname}]"
                if fname not in seen_media:
                    seen_media.add(fname)
                    media_files.append(str(fpath))

        meaning_styled = style_meaning_examples(entry.get("Meaning", ""))

        note = genanki.Note(
            model=model,
            fields=[
                word,
                entry.get("Phonetic", ""),
                entry.get("POS", ""),
                entry.get("Mnemonic", ""),
                meaning_styled,
                entry.get("Phrases", ""),
                entry.get("Synonyms", ""),
                entry.get("Antonyms", ""),
                entry.get("Derivatives", ""),
                entry.get("Notes", ""),
                entry.get("Unit", ""),
                audio_field,
            ],
            tags=[entry["Unit"].replace(" ", "_")],
            guid=genanki.guid_for(entry["Unit"], word),
        )
        decks[deck_name].add_note(note)
        notes_added += 1

    pkg = genanki.Package(list(decks.values()))
    pkg.media_files = media_files
    pkg.write_to_file(str(out_path))

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Wrote {out_path} ({size_mb:.2f} MB) | Decks: {len(decks)} | Notes: {notes_added} | Media files: {len(media_files)}")
    return len(decks), notes_added, len(media_files), size_mb


def main():
    vocab = json.loads(VOCAB_JSON.read_text(encoding="utf-8"))
    audio_map = json.loads(AUDIO_MAP_PATH.read_text(encoding="utf-8")) if AUDIO_MAP_PATH.exists() else {}

    model = genanki.Model(
        MODEL_ID,
        "2027红宝书考研词汇卡片",
        fields=[
            {"name": "Word"},
            {"name": "Phonetic"},
            {"name": "POS"},
            {"name": "Mnemonic"},
            {"name": "Meaning"},
            {"name": "Phrases"},
            {"name": "Synonyms"},
            {"name": "Antonyms"},
            {"name": "Derivatives"},
            {"name": "Notes"},
            {"name": "Unit"},
            {"name": "Audio"},
        ],
        templates=[
            {
                "name": "RedBook Card",
                "qfmt": FRONT_TEMPLATE,
                "afmt": BACK_TEMPLATE,
            }
        ],
        css=CARD_CSS,
    )

    bikaoci_entries = [e for e in vocab if e["Unit"].startswith("必考词")]
    jichuci_entries = [e for e in vocab if e["Unit"].startswith("基础词")]

    export_package(
        bikaoci_entries,
        audio_map,
        model,
        Path("/Users/chenyiyan/Desktop/书/红宝书_必考词.apkg"),
        deck_prefix="2027红宝书必考词",
        include_section=False,
    )
    export_package(
        jichuci_entries,
        audio_map,
        model,
        Path("/Users/chenyiyan/Desktop/书/红宝书_基础词.apkg"),
        deck_prefix="2027红宝书基础词",
        include_section=False,
    )
    export_package(
        vocab,
        audio_map,
        model,
        OUT_APKG,
        deck_prefix="2027红宝书考研词汇",
        include_section=True,
    )


if __name__ == "__main__":
    main()
