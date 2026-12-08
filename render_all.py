import concurrent.futures
import json
from pathlib import Path
from typing import Any

import pymupdf as fitz
from PIL import Image

PDF_PATH = Path("/Users/chenyiyan/Desktop/书/2027红宝书_副本.pdf")
CACHE_DIR = Path("/Users/chenyiyan/Desktop/书/.cache")
PAGES_DIR = CACHE_DIR / "pages"
MANIFEST_PATH = CACHE_DIR / "ocr_manifest.json"

# 0-indexed PDF pages:
#   必考词 (Unit 1-26): PDF p.9..199   -> 0-indexed 8..198
#   基础词 (Unit 1-30): PDF p.200..405 -> 0-indexed 199..404
#   基础词 (Unit 31):   PDF p.406..413 -> 0-indexed 405..412
FIRST_PNO = 8
LAST_DETAILED_PNO = 404
FIRST_COMPACT_PNO = 405
LAST_PNO = 412


def is_blue_tint(r: int, g: int, b: int) -> bool:
    return (b - r >= 8) and (b >= 170) and (r >= 135) and (g >= 155)


def is_rule_pixel(r: int, g: int, b: int) -> bool:
    """Detect light-blue or gray horizontal divider rules (not white background)."""
    return is_blue_tint(r, g, b) or (min(r, g, b) < 225 and max(r, g, b) < 235)


def find_full_width_rules(img: Image.Image, y_min_f: float, y_max_f: float) -> list[float]:
    """Find y-fractions of full-width horizontal lines crossing both columns and the gutter."""
    w, h = img.size
    px = img.load()
    x0, x1 = int(w * 0.12), int(w * 0.88)
    gx0, gx1 = int(w * 0.485), int(w * 0.520)

    rule_rows: list[int] = []
    for y in range(int(h * y_min_f), int(h * y_max_f)):
        hits = 0
        tot = 0
        for x in range(x0, x1, 4):
            if is_rule_pixel(*px[x, y]):
                hits += 1
            tot += 1
        if tot and (hits / tot) >= 0.72:
            # Must also cross the center gutter so two aligned column banners aren't misidentified
            ghits = sum(1 for x in range(gx0, gx1, 2) if is_rule_pixel(*px[x, y]))
            gtot = max(1, len(range(gx0, gx1, 2)))
            if ghits / gtot >= 0.65:
                rule_rows.append(y)

    # Group contiguous rule rows and filter out tall blocks (> 1.5% page height)
    groups: list[tuple[int, int]] = []
    for y in rule_rows:
        if not groups or y > groups[-1][1] + 2:
            groups.append((y, y))
        else:
            groups[-1] = (groups[-1][0], y)

    centers: list[float] = []
    for a, b in groups:
        if (b - a + 1) / h <= 0.015:
            centers.append(round(((a + b) / 2.0) / h, 4))
    return centers


def detect_thin_bands_in_rgb(img: Image.Image, body_top_y: float, body_bottom_y: float) -> list[tuple[float, float]]:
    """Detect thin blue headword bands in a cropped column RGB image."""
    w, h = img.size
    px = img.load()
    body_frac = max(0.05, body_bottom_y - body_top_y)
    min_h_col = 0.008 / body_frac
    max_h_col = 0.028 / body_frac

    x0, x1 = int(w * 0.04), int(w * 0.96)
    step = max(2, w // 250)
    blue_rows: list[int] = []
    for y in range(h):
        blue_xs = [x for x in range(x0, x1, step) if is_blue_tint(*px[x, y])]
        tot = max(1, len(range(x0, x1, step)))
        if blue_xs and (len(blue_xs) / tot) >= 0.35 and (blue_xs[-1] - blue_xs[0]) >= 0.65 * w:
            blue_rows.append(y)

    bands: list[tuple[int, int]] = []
    for y in blue_rows:
        if not bands or y > bands[-1][1] + 5:
            bands.append((y, y))
        else:
            bands[-1] = (bands[-1][0], y)

    out: list[tuple[float, float]] = []
    for a, b in bands:
        frac_h = (b - a + 1) / h
        if min_h_col <= frac_h <= max_h_col:
            out.append((round(a / h, 4), round(b / h, 4)))
    return out


def detect_detailed_layout(page: fitz.Page) -> dict[str, Any]:
    pix = page.get_pixmap(dpi=100, alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    w, h = img.size
    px = img.load()

    def scan_col_thin_bands(x_start_f: float, x_end_f: float, y_start_f: float, y_end_f: float) -> list[tuple[float, float]]:
        x0, x1 = int(w * x_start_f), int(w * x_end_f)
        rows = []
        for y in range(int(h * y_start_f), int(h * y_end_f)):
            hits = sum(1 for x in range(x0, x1, 3) if is_blue_tint(*px[x, y]))
            tot = max(1, len(range(x0, x1, 3)))
            if hits / tot >= 0.40:
                rows.append(y)
        bands: list[tuple[int, int]] = []
        for y in rows:
            if not bands or y > bands[-1][1] + 3:
                bands.append((y, y))
            else:
                bands[-1] = (bands[-1][0], y)
        return [(a / h, b / h) for (a, b) in bands if 0.008 <= ((b - a + 1) / h) <= 0.028]

    left_thin = scan_col_thin_bands(0.10, 0.48, 0.06, 0.94)
    right_thin = scan_col_thin_bands(0.52, 0.90, 0.06, 0.94)

    # Full-width horizontal rules in preview region [0.22, 0.56]
    top_rules = find_full_width_rules(img, 0.22, 0.56)
    body_top_y = 0.070
    is_unit_start = False

    if top_rules:
        # Lowest rule in [0.24, 0.56] above the first thin word banner
        first_word_y = min(
            [left_thin[0][0]] if left_thin else [0.95]
            + ([right_thin[0][0]] if right_thin else [0.95])
        )
        cands = [r for r in top_rules if 0.24 <= r <= first_word_y + 0.006]
        if cands:
            body_top_y = max(cands) + 0.004
            is_unit_start = True

    # Detect Unit-end bottom rule (separates last word from quote below)
    body_bottom_y = 0.942
    bottom_rules = find_full_width_rules(img, max(body_top_y + 0.08, 0.16), 0.932)
    if bottom_rules:
        # Take the highest full-width bottom rule below all detected word bands
        last_word_y = max(
            ([b[1] for b in left_thin] if left_thin else [0.0])
            + ([b[1] for b in right_thin] if right_thin else [0.0])
        )
        end_cands = [r for r in bottom_rules if r >= last_word_y + 0.015]
        if end_cands:
            body_bottom_y = min(end_cands) - 0.004

    # Refine center split mid_x in [0.490, 0.520]
    left_ends: list[int] = []
    right_starts: list[int] = []
    for y0_f, y1_f in left_thin:
        if y0_f < body_top_y or y1_f > body_bottom_y:
            continue
        ym = int(((y0_f + y1_f) / 2.0) * h)
        l_xs = [x for x in range(int(w * 0.45), int(w * 0.515)) if is_blue_tint(*px[x, ym])]
        if l_xs:
            left_ends.append(max(l_xs))
    for y0_f, y1_f in right_thin:
        if y0_f < body_top_y or y1_f > body_bottom_y:
            continue
        ym = int(((y0_f + y1_f) / 2.0) * h)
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
        "mode": "detailed",
        "is_unit_start": is_unit_start,
        "body_top_y": round(body_top_y, 4),
        "body_bottom_y": round(body_bottom_y, 4),
        "left_x0": 0.075,
        "right_x1": 0.935,
        "mid_x": mid_x,
    }


def process_page_batch(pnos: list[int]) -> list[dict[str, Any]]:
    doc = fitz.open(str(PDF_PATH))
    results: list[dict[str, Any]] = []

    for pno in pnos:
        layout_path = PAGES_DIR / f"p{pno:03d}_layout.json"
        left_path = PAGES_DIR / f"p{pno:03d}_left.jpg"
        right_path = PAGES_DIR / f"p{pno:03d}_right.jpg"
        unit_path = PAGES_DIR / f"p{pno:03d}_unit.jpg"

        if layout_path.exists() and left_path.exists() and right_path.exists():
            layout = json.loads(layout_path.read_text(encoding="utf-8"))
            if not layout.get("is_unit_start") or unit_path.exists():
                results.append(layout)
                continue

        page = doc[pno]
        rect = page.rect
        w, h = rect.width, rect.height

        if pno <= LAST_DETAILED_PNO:
            layout = detect_detailed_layout(page)
        else:
            # Compact Unit 31 pages (PDF p.406-413)
            body_top_y = 0.238 if pno == FIRST_COMPACT_PNO else 0.070
            body_bottom_y = 0.495 if pno == LAST_PNO else 0.942
            layout = {
                "mode": "compact",
                "is_unit_start": (pno == FIRST_COMPACT_PNO),
                "body_top_y": body_top_y,
                "body_bottom_y": body_bottom_y,
                "left_x0": 0.075,
                "right_x1": 0.935,
                "mid_x": 0.503,
            }

        layout["pno"] = pno
        layout["pdf_page"] = pno + 1
        layout["section"] = "必考词" if pno <= 198 else "基础词"

        left_rect = fitz.Rect(w * layout["left_x0"], h * layout["body_top_y"], w * layout["mid_x"], h * layout["body_bottom_y"])
        right_rect = fitz.Rect(w * layout["mid_x"], h * layout["body_top_y"], w * layout["right_x1"], h * layout["body_bottom_y"])

        left_pix = page.get_pixmap(clip=left_rect, dpi=300, alpha=False)
        right_pix = page.get_pixmap(clip=right_rect, dpi=300, alpha=False)

        left_img = Image.frombytes("RGB", [left_pix.width, left_pix.height], left_pix.samples)
        right_img = Image.frombytes("RGB", [right_pix.width, right_pix.height], right_pix.samples)

        if layout["mode"] == "detailed":
            layout["left_bands"] = detect_thin_bands_in_rgb(left_img, layout["body_top_y"], layout["body_bottom_y"])
            layout["right_bands"] = detect_thin_bands_in_rgb(right_img, layout["body_top_y"], layout["body_bottom_y"])
        else:
            layout["left_bands"] = []
            layout["right_bands"] = []

        left_img.save(str(left_path), format="JPEG", quality=95)
        right_img.save(str(right_path), format="JPEG", quality=95)

        if layout["is_unit_start"]:
            unit_rect = fitz.Rect(w * 0.20, h * 0.06, w * 0.80, h * 0.27)
            unit_pix = page.get_pixmap(clip=unit_rect, dpi=150, alpha=False)
            unit_img = Image.frombytes("RGB", [unit_pix.width, unit_pix.height], unit_pix.samples)
            unit_img.save(str(unit_path), format="JPEG", quality=92)

        layout_path.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append(layout)

    return results


def main():
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    all_pnos = list(range(FIRST_PNO, LAST_PNO + 1))
    # Split into 6 worker chunks
    n_workers = 6
    chunks = [all_pnos[i::n_workers] for i in range(n_workers)]

    all_layouts: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
        for chunk_res in pool.map(process_page_batch, chunks):
            all_layouts.extend(chunk_res)

    all_layouts.sort(key=lambda d: d["pno"])

    manifest: list[dict[str, str]] = []
    unit_starts_bikaoci = []
    unit_starts_jichuci = []
    unit_ends = []

    for lay in all_layouts:
        pno = lay["pno"]
        manifest.append({"id": f"p{pno:03d}_left", "path": str(PAGES_DIR / f"p{pno:03d}_left.jpg")})
        manifest.append({"id": f"p{pno:03d}_right", "path": str(PAGES_DIR / f"p{pno:03d}_right.jpg")})
        if lay.get("is_unit_start"):
            manifest.append({"id": f"p{pno:03d}_unit", "path": str(PAGES_DIR / f"p{pno:03d}_unit.jpg")})
            if lay["section"] == "必考词":
                unit_starts_bikaoci.append(lay["pdf_page"])
            else:
                unit_starts_jichuci.append(lay["pdf_page"])
        if lay.get("body_bottom_y", 0.942) < 0.940 and lay["mode"] == "detailed":
            unit_ends.append((lay["pdf_page"], lay["body_bottom_y"]))

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Rendered pages: {len(all_layouts)} (PDF p.{FIRST_PNO+1}..{LAST_PNO+1})")
    print(f"Manifest entries: {len(manifest)}")
    print(f"Unit starts 必考词 ({len(unit_starts_bikaoci)}): {unit_starts_bikaoci}")
    print(f"Unit starts 基础词 ({len(unit_starts_jichuci)}): {unit_starts_jichuci}")
    print(f"Unit end cuts detected ({len(unit_ends)}): {unit_ends[:10]} ...")


if __name__ == "__main__":
    main()
