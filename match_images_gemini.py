"""
Match scraped product images to client CSV rows using Google Gemini.

The client file has a combined `name` column. The scraped file splits product
details across product, variant, species, category, and Image Url.

Set GEMINI_API_KEY (or GOOGLE_API_KEY) before running.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
import requests
from pathlib import Path
from dotenv import load_dotenv

from google import genai
from google.genai import types

load_dotenv()
# DEFAULT_CONFIG_PATH = Path(__file__).parent / "config.json"

DEFAULT_CLIENT = Path(__file__).parent / "input/wfs_client_data.csv"
# DEFAULT_SCRAPED = Path(__file__).parent / "output/wfs_scraped_data.csv"
DEFAULT_SCRAPED = Path(__file__).parent / "scraped_data/wfs_scraped_data.csv"
DEFAULT_OUTPUT = Path(__file__).parent / "output/wfs_client_data_with_images.csv"
DEFAULT_REPORT = Path(__file__).parent / "output/match_report.csv"
DEFAULT_CACHE = Path(__file__).parent / "output/gemini_match_cache.json"
DEFAULT_MATCH_COLUMN = "name"

IMAGE_COLUMNS = [
    "base_image",
    "small_image",
    "thumbnail_image",
    "swatch_image",
    "additional_image",
]

DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_BATCH_SIZE = 15
DEFAULT_RETRY_WAIT = 8


def load_config(path: Path) -> dict:
    """Load config.json. Returns {} if the file is missing."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def resolve_column(row: dict, desired_name: str) -> str:
    """Look up a value in a CSV row by column name, case-insensitively.

    The client CSV's real header may differ in case from what a human typed
    into config.json (e.g. "Name" vs "name"), so match loosely instead of
    failing silently on a hardcoded key.
    """
    if desired_name in row:
        return (row.get(desired_name) or "").strip()

    lowered_target = desired_name.strip().lower()
    for key in row:
        if key and key.strip().lower() == lowered_target:
            return (row.get(key) or "").strip()

    return ""


def extract_series(additional_attributes: str) -> str:
    if not additional_attributes:
        return ""
    match = re.search(r"series=([^,]+)", additional_attributes)
    return match.group(1).strip() if match else ""


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    return fieldnames, rows



def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(fieldnames=fieldnames, f=handle)
        writer.writeheader()
        writer.writerows(rows)


def load_cache(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def save_cache(path: Path, cache: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=2, ensure_ascii=False)


def build_scraped_catalog(scraped_rows: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    catalog: list[dict] = []
    by_id: dict[str, dict] = {}

    for index, row in enumerate(scraped_rows, start=1):
        item_id = f"S{index:04d}"
        item = {
            "id": item_id,
            "product": (row.get("product") or "").strip(),
            "variant": (row.get("variant") or "").strip(),
            "species": (row.get("species") or "").strip(),
            "category": (row.get("category") or "").strip(),
            "specs": (row.get("specs") or "").strip(),
        }
        catalog.append(item)
        by_id[item_id] = row

    return catalog, by_id


def build_client_payload(client_rows: list[dict], match_column: str = DEFAULT_MATCH_COLUMN) -> list[dict]:
    payload: list[dict] = []
    for row in client_rows:
        payload.append(
            {
                "sku": (row.get("sku") or "").strip(),
                "name": resolve_column(row, match_column),
                "series": extract_series(row.get("additional_attributes", "") or ""),
                "category": (row.get("categories") or "").strip(),
            }
        )
    return payload


def build_prompt(client_batch: list[dict], catalog: list[dict]) -> str:
    return f"""You are an expert at matching flooring product records between two databases.

TASK
For each CLIENT product below, pick the single SCRAPED catalog entry that refers to the SAME real-world product (same collection/line + color/style/variant). The goal is to assign the correct product image URL.

IMPORTANT MATCHING RULES
1. Client `name` combines product line, color/variant, species, dimensions, and SKU in one string.
2. Scraped data splits those fields into separate columns: product, variant, species, category.
3. Product line names often DIFFER between sources. Examples:
   - Client "American Dream Portage Glacier" -> scraped "Florence XL" + variant "Portage Glacier"
   - Client "Bistro Beavers Bend" -> scraped "Sarasota Plank" + variant "Beavers Bend"
   - Client "Revival Eden" -> scraped "Florence XL" + variant "Eden"
   - Client "Horseshoe Hobnail Hickory" -> scraped "Horseshoe Hickory & Oak" + variant "Hobnail Hickory 4\\" Hand Scraped"
   - Client "Old River Carbon Oak" -> scraped "Old River Wire Brushed" + variant "Carbon"
   - Client "Commercial Excellence 2305" -> scraped variant "2305, 2405"
4. Use client `series` when present — it often maps to the scraped `product` line.
5. Prefer exact color/variant matches over loose word overlap.
6. Do NOT match products just because they share a common word like "Natural", "Oak", or "Grace".
7. Species (Birch, Oak, Hickory, etc.) and product family (Hardwood, Vinyl, Carpet) must align when possible.
8. If no scraped entry is a confident match, return scraped_id as null.
9. Use `specs` (dimensions, thickness, finish, etc.) to improve matching when available.

CLIENT PRODUCTS
{json.dumps(client_batch, indent=2, ensure_ascii=False)}

SCRAPED CATALOG (only pick ids from this list)
{json.dumps(catalog, indent=2, ensure_ascii=False)}

Return ONLY valid JSON (no markdown) as an array:
[
  {{
    "sku": "<client sku>",
    "scraped_id": "S0001" or null,
    "confidence": <integer 0-100>,
    "reason": "<one short sentence>"
  }}
]

Include one object per client product, in the same order as the client list.
"""


def parse_gemini_response(text: str, expected_skus: list[str]) -> list[dict]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Gemini response is not a JSON array")

    by_sku = {item.get("sku"): item for item in data if isinstance(item, dict)}
    results: list[dict] = []
    for sku in expected_skus:
        item = by_sku.get(sku, {})
        scraped_id = item.get("scraped_id")
        if scraped_id in ("", "null", "None"):
            scraped_id = None
        results.append(
            {
                "sku": sku,
                "scraped_id": scraped_id,
                "confidence": int(item.get("confidence", 0) or 0),
                "reason": str(item.get("reason", "") or "").strip(),
            }
        )
    return results


def call_gemini(
    client: genai.Client,
    model: str,
    prompt: str,
    retries: int = 5,
) -> str:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
            text = (response.text or "").strip()
            if not text:
                raise ValueError("Empty response from Gemini")
            return text
        except Exception as exc:  # noqa: BLE001 - retry on API errors
            last_error = exc
            error_text = str(exc)
            wait_seconds = DEFAULT_RETRY_WAIT * attempt
            if "429" in error_text or "RESOURCE_EXHAUSTED" in error_text:
                retry_match = re.search(r"retry in ([0-9.]+)s", error_text, re.IGNORECASE)
                if retry_match:
                    wait_seconds = max(int(float(retry_match.group(1))) + 1, wait_seconds)
                print(f"Rate limited, waiting {wait_seconds}s before retry {attempt}/{retries}...")
            if attempt < retries:
                time.sleep(wait_seconds)
    raise RuntimeError(f"Gemini request failed after {retries} attempts: {last_error}")


def match_batch(
    client: genai.Client,
    model: str,
    client_batch: list[dict],
    catalog: list[dict],
) -> list[dict]:
    prompt = build_prompt(client_batch, catalog)
    expected_skus = [row["sku"] for row in client_batch]
    response_text = call_gemini(client, model, prompt)
    return parse_gemini_response(response_text, expected_skus)

def get_api_key() -> str:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not found in environment")
    return api_key

    # api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    # if not api_key:
    #     raise RuntimeError("Missing API key. Set GEMINI_API_KEY or GOOGLE_API_KEY in your environment.")
    # return api_key


def merge_images_gemini(
    client_path: Path,
    scraped_path: Path,
    output_path: Path,
    report_path: Path,
    cache_path: Path,
    model: str,
    batch_size: int,
    min_confidence: int,
    refresh: bool,
    match_column: str = DEFAULT_MATCH_COLUMN,
    retry_unmatched: bool = False,
    rebuild_only: bool = False,
    images_dir: Path | None = None,   # ✅ ADD THIS
) -> dict:
    client_fields, client_rows = read_csv(client_path)
    _, scraped_rows = read_csv(scraped_path)
    catalog, scraped_by_id = build_scraped_catalog(scraped_rows)
    cache = {} if refresh else load_cache(cache_path)

    retry_skus: set[str] = set()
    if retry_unmatched and not refresh:
        for sku, entry in cache.items():
            scraped_id = entry.get("scraped_id")
            confidence = int(entry.get("confidence", 0) or 0)
            if not scraped_id or confidence < min_confidence:
                retry_skus.add(sku)
        print(f"Retrying {len(retry_skus)} previously unmatched rows...")

    gemini_client = None if rebuild_only else genai.Client(api_key=get_api_key())

    extra_fields = [
        "matched_image_url",
        "Image Path",
        "match_percent",
        "match_score",
        "matched_product",
        "matched_variant",
        "matched_species",
        "matched_specs",
        "match_status",
        "match_reason",
    ]
    output_fields = list(client_fields)
    for field in extra_fields:
        if field not in output_fields:
            output_fields.append(field)

    report_rows: list[dict] = []
    stats = {
        "matched": 0,
        "low_confidence": 0,
        "unmatched": 0,
        "cache_hits": 0,
        "api_batches": 0,
    }
    percent_values: list[float] = []

    pending_rows: list[dict] = []
    for row in client_rows:
        sku = (row.get("sku") or "").strip()
        if not sku:
            print("\nSkip record, sku is missing!\n")
            continue

        if retry_unmatched and sku in retry_skus:
            pending_rows.append(row)
        elif sku and sku in cache and not refresh:
            stats["cache_hits"] += 1
        elif not refresh and sku in cache:
            stats["cache_hits"] += 1
        else:
            pending_rows.append(row)

    for start in range(0, len(pending_rows), batch_size):
        if rebuild_only:
            break
        batch = pending_rows[start : start + batch_size]
        client_batch = build_client_payload(batch, match_column)
        print(f"Calling Gemini for rows {start + 1}-{start + len(batch)} of {len(pending_rows)}...")
        matches = match_batch(gemini_client, model, client_batch, catalog)
        stats["api_batches"] += 1

        for match in matches:
            cache[match["sku"]] = match
        save_cache(cache_path, cache)
        time.sleep(60)

    for client_row in client_rows:
        sku = (client_row.get("sku") or "").strip()
        name = resolve_column(client_row, match_column)
        match = cache.get(sku, {})
        scraped_id = match.get("scraped_id")
        confidence = int(match.get("confidence", 0) or 0)
        reason = str(match.get("reason", "") or "")

        scraped_row = scraped_by_id.get(scraped_id) if scraped_id else None
        valid_match = scraped_row is not None and confidence >= min_confidence

        if not valid_match:
            stats["unmatched"] += 1
            client_row["matched_image_url"] = ""
            client_row["match_percent"] = str(confidence)
            client_row["match_score"] = ""
            client_row["matched_product"] = ""
            client_row["matched_variant"] = ""
            client_row["matched_species"] = ""
            client_row["matched_specs"] = ""
            client_row["match_status"] = "unmatched"
            client_row["match_reason"] = reason
            report_rows.append(
                {
                    "sku": sku,
                    "name": name,
                    "match_percent": str(confidence),
                    "match_score": "",
                    "status": "unmatched",
                    "matched_product": "",
                    "matched_variant": "",
                    "image_url": "",
                    "match_reason": reason,
                }
            )
            continue


        image_url = scraped_row.get("Image Url", "") or scraped_row.get("image_url", "") or ""
        percent_values.append(float(confidence))
        image_path = ""

        if image_url and images_dir:
            file_name = f"{sku}.jpg"
            save_path = images_dir / file_name

            if download_image(image_url, save_path):
                image_path = str(file_name)


        status = "matched" if confidence >= 70 else "low_confidence"
        if status == "matched":
            stats["matched"] += 1
        else:
            stats["low_confidence"] += 1

        for col in IMAGE_COLUMNS:
            if col in client_row:
                client_row[col] = image_url

        client_row["matched_image_url"] = image_url
        client_row["Image Path"] = image_path
        client_row["match_percent"] = str(confidence)
        client_row["match_score"] = "gemini"
        client_row["matched_product"] = scraped_row.get("product", "")
        client_row["matched_variant"] = scraped_row.get("variant", "")
        client_row["matched_species"] = scraped_row.get("species", "")
        client_row["matched_specs"] = scraped_row.get("specs", "")
        client_row["match_status"] = status
        client_row["match_reason"] = reason

        report_rows.append(
            {
                "sku": sku,
                "name": name,
                "match_percent": str(confidence),
                "match_score": "gemini",
                "status": status,
                "matched_product": scraped_row.get("product", ""),
                "matched_variant": scraped_row.get("variant", ""),
                "matched_specs": scraped_row.get("specs", ""),
                "image_url": image_url,
                "match_reason": reason,
            }
        )

    write_csv(output_path, output_fields, client_rows)
    write_csv(
        report_path,
        [
            "sku",
            "name",
            "match_percent",
            "match_score",
            "status",
            "matched_product",
            "matched_variant",
            "matched_specs",
            "image_url",
            "match_reason",
        ],
        report_rows,
    )

    stats["total"] = len(client_rows)
    stats["avg_match_percent"] = (
        round(sum(percent_values) / len(percent_values), 1) if percent_values else 0.0
    )
    return stats

def download_image(image_url: str, save_path: Path) -> bool:
    try:
        if not image_url:
            return False

        response = requests.get(image_url, timeout=20, stream=True)
        if response.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(response.content)
            return True

    except Exception as e:
        print(f"Image download failed: {e}")

    return False


def main() -> None:
    output_root = Path(__file__).parent / "output"
    output_root.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(
        description="Assign scraped images to client products using Google Gemini."
    )

    parser.add_argument("--match-column", default=None,
                         help="Client CSV column holding the product name to match on "
                              "(overrides config.json's match_column_name)")
    parser.add_argument("--model", default=None)
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--min-confidence", type=int, default=None)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore cache and re-run all Gemini matching",
    )
    parser.add_argument(
        "--retry-unmatched",
        action="store_true",
        help="Re-run only rows that were previously unmatched",
    )
    parser.add_argument(
        "--rebuild-only",
        action="store_true",
        help="Rebuild output CSV/report from cache without calling Gemini",
    )
    args = parser.parse_args()

    CONFIG_PATH = Path(__file__).parent / "config.json"
    config = load_config(CONFIG_PATH)
    gemini_cfg = config.get("gemini", {})

    # def cfg_path(cli_value, key, default):
    #     if cli_value is not None:
    #         return cli_value
    #     value = paths.get(key)
    #     return Path(value) if value else default

    # client_path = cfg_path(args.client, "client_csv", DEFAULT_CLIENT)
    # scraped_path = cfg_path(args.scraped, "scraped_csv", DEFAULT_SCRAPED)
    # output_path = cfg_path(args.output, "output_csv", DEFAULT_OUTPUT)
    # report_path = cfg_path(args.report, "report_csv", DEFAULT_REPORT)
    # cache_path = cfg_path(args.cache, "cache_file", DEFAULT_CACHE)

    client_path = DEFAULT_CLIENT
    scraped_path = DEFAULT_SCRAPED
    output_path = DEFAULT_OUTPUT
    report_path = DEFAULT_REPORT
    cache_path = DEFAULT_CACHE

    match_column = (
        args.match_column
        or config.get("match_column_name")
        or DEFAULT_MATCH_COLUMN
    )
    model = args.model or gemini_cfg.get("model") or DEFAULT_MODEL
    batch_size = args.batch_size or gemini_cfg.get("batch_size") or DEFAULT_BATCH_SIZE
    min_confidence = (
        args.min_confidence
        if args.min_confidence is not None
        else gemini_cfg.get("min_confidence", 50)
    )

    images_dir = Path(__file__).parent / "output/images"
    images_dir.mkdir(parents=True, exist_ok=True)

    stats = merge_images_gemini(
        client_path=client_path,
        scraped_path=scraped_path,
        output_path=output_path,
        report_path=report_path,
        cache_path=cache_path,
        model=model,
        batch_size=batch_size,
        min_confidence=min_confidence,
        refresh=args.refresh,
        match_column=match_column,
        images_dir = images_dir,
        retry_unmatched=args.retry_unmatched,
        rebuild_only=args.rebuild_only,
    )

    print("Gemini image matching complete")
    print(f"  Total client rows:  {stats['total']}")
    print(f"  Matched:            {stats['matched']}")
    print(f"  Low confidence:     {stats['low_confidence']}")
    print(f"  Unmatched:          {stats['unmatched']}")
    print(f"  Cache hits:         {stats['cache_hits']}")
    print(f"  API batches called: {stats['api_batches']}")
    print(f"  Avg match percent:  {stats['avg_match_percent']}% (matched rows)")
    print(f"  Output CSV:         {output_path}")
    print(f"  Match report:       {report_path}")
    print(f"  Cache file:         {cache_path}")


if __name__ == "__main__":
    main()
