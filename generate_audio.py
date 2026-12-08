import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")

import edge_tts

VOCAB_JSON = Path("/Users/chenyiyan/Desktop/书/vocabulary_full.json")
CACHE_DIR = Path("/Users/chenyiyan/Desktop/书/.cache")
AUDIO_DIR = CACHE_DIR / "audio"
AUDIO_MAP_PATH = CACHE_DIR / "audio_map.json"

VOICE = "en-US-JennyNeural"
CONCURRENCY = 10
MAX_RETRIES = 4


def to_speakable(word: str) -> str:
    """Convert red-book headword notation into clean speakable English text."""
    # e.g. "behavior/behaviour" -> "behavior", "judg(e)ment" -> "judgement"
    s = word.split("/")[0].strip()
    s = s.replace("(", "").replace(")", "")
    s = re.sub(r"\s+", " ", s).strip(" .,;:")
    return s


def make_filename(speakable: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", speakable.lower()).strip("_")[:48]
    h = hashlib.md5(speakable.encode("utf-8")).hexdigest()[:8]
    return f"hongbaoshu_{slug}_{h}.mp3"


async def synth_one(sem: asyncio.Semaphore, speakable: str, out_path: Path) -> bool:
    if out_path.exists() and out_path.stat().st_size > 1000:
        return True

    tmp_path = out_path.with_suffix(".mp3.tmp")
    async with sem:
        for attempt in range(MAX_RETRIES):
            try:
                comm = edge_tts.Communicate(speakable, VOICE)
                await comm.save(str(tmp_path))
                if tmp_path.exists() and tmp_path.stat().st_size > 1000:
                    tmp_path.replace(out_path)
                    return True
            except Exception as exc:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                if attempt == MAX_RETRIES - 1:
                    print(f"[FAIL] {speakable!r}: {exc}", flush=True)
                    return False
                await asyncio.sleep(1.0 * (2 ** attempt))
    return False


async def main_async():
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    vocab = json.loads(VOCAB_JSON.read_text(encoding="utf-8"))

    audio_map: dict[str, str] = {}
    unique_tasks: dict[str, Path] = {}
    for entry in vocab:
        word = entry["Word"]
        speakable = to_speakable(word)
        if not speakable:
            continue
        fname = make_filename(speakable)
        audio_map[word] = fname
        unique_tasks[speakable] = AUDIO_DIR / fname

    AUDIO_MAP_PATH.write_text(json.dumps(audio_map, ensure_ascii=False, indent=2), encoding="utf-8")

    pending = [(spk, p) for spk, p in unique_tasks.items() if not (p.exists() and p.stat().st_size > 1000)]
    print(f"Total words: {len(vocab)} | Unique audio targets: {len(unique_tasks)} | Pending: {len(pending)}", flush=True)

    if not pending:
        print("All MP3 files already generated.", flush=True)
        return

    sem = asyncio.Semaphore(CONCURRENCY)
    done = 0
    failed = 0

    async def worker(spk: str, p: Path):
        nonlocal done, failed
        ok = await synth_one(sem, spk, p)
        done += 1
        if not ok:
            failed += 1
        if done % 200 == 0 or done == len(pending):
            print(f"Audio progress: {done}/{len(pending)} (failed={failed})", flush=True)

    await asyncio.gather(*(worker(spk, p) for spk, p in pending))
    print(f"Finished audio generation: {len(pending) - failed}/{len(pending)} succeeded, {failed} failed.", flush=True)


if __name__ == "__main__":
    asyncio.run(main_async())
