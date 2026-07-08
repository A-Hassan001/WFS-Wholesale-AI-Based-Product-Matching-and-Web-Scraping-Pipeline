from __future__ import annotations
import sys
import json
import argparse
import subprocess

from pathlib import Path
from dotenv import load_dotenv

import match_images_gemini as matcher


ROOT = Path(__file__).parent
load_dotenv()

CLIENT_PATH = ROOT / "input/wfs_client_data.csv"
SCRAPED_PATH = ROOT / "scraped_data/wfs_scraped_data.csv"
OUTPUT_PATH = ROOT / "output/wfs_client_data_with_images.csv"
REPORT_PATH = ROOT / "output/match_report.csv"
CACHE_PATH = ROOT / "output/gemini_match_cache.json"
IMAGES_DIR = ROOT / "output/images"

DEFAULT_CONFIG_PATH = ROOT / "config.json"


def load_config(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"config.json not found at {path}")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def run_spider(project_dir: str, spider_name: str) -> None:
    """Run scrapy spider"""
    print(f"Running spider '{spider_name}'...")
    result = subprocess.run(
        [sys.executable, "-m", "scrapy", "crawl", spider_name],
        cwd=str(ROOT),
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Spider failed with exit code {result.returncode}")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--match-column", default=None)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--skip-scrape", action="store_true")  # ✅ added

    args = parser.parse_args()

    load_dotenv()

    config = load_config(args.config)
    gemini_cfg = config.get("gemini", {})

    client_path = CLIENT_PATH
    scraped_path = SCRAPED_PATH
    output_path = OUTPUT_PATH
    report_path = REPORT_PATH
    cache_path = CACHE_PATH
    images_dir = IMAGES_DIR

    images_dir.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # ✅ RUN SPIDER HERE
    if not args.skip_scrape:
        run_spider(
            project_dir="wfswholesale",
            spider_name="wfs",
        )

    match_column = (
        args.match_column
        or config.get("match_column_name")
        or "name"
    )

    stats = matcher.merge_images_gemini(
        client_path=client_path,
        scraped_path=scraped_path,
        output_path=output_path,
        report_path=report_path,
        cache_path=cache_path,
        model=gemini_cfg.get("model", matcher.DEFAULT_MODEL),
        batch_size=gemini_cfg.get("batch_size", matcher.DEFAULT_BATCH_SIZE),
        min_confidence=gemini_cfg.get("min_confidence", 50),
        refresh=args.refresh,
        match_column=match_column,
        retry_unmatched=False,
        rebuild_only=False,
        images_dir=images_dir,
    )

    print("\n=== PIPELINE COMPLETE ===")
    print(f"Total rows:        {stats['total']}")
    print(f"Matched:           {stats['matched']}")
    print(f"Low confidence:    {stats['low_confidence']}")
    print(f"Unmatched:         {stats['unmatched']}")
    print(f"Cache hits:        {stats['cache_hits']}")
    print(f"API calls:         {stats['api_batches']}")
    print(f"Avg match:         {stats['avg_match_percent']}%")
    print(f"Output CSV:        {output_path}")
    print(f"Images directory:  {images_dir}")


if __name__ == "__main__":
    main()
