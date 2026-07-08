# WFS Wholesale AI-Based Product Matching and Web Scraping Pipeline

## Overview

This project implements an automated pipeline for matching client product data with web-scraped catalog data using Google Gemini AI. The system enriches client CSV files with product images, variants, specifications, and confidence scores through intelligent product matching.

## Project Flow

### 1. Web Scraping Phase
- **Technology**: Scrapy framework
- **Target**: WFS Wholesale product catalog (wfswholesale.com)
- **Spider**: `wfswholesale/spiders/wfs.py` crawls product categories and extracts:
  - Product names and variants
  - Species and specifications
  - Product images and URLs
  - Category classifications
- **Output**: `scraped_data/wfs_scraped_data.csv`

### 2. Product Matching Phase
- **Technology**: Google Gemini AI (gemini-2.5-flash)
- **Process**: `match_images_gemini.py` performs intelligent matching:
  - Loads client data from `input/wfs_client_data.csv`
  - Builds product catalog from scraped data
  - Processes client products in configurable batches (default: 15 items)
  - Uses AI to match client products with scraped catalog entries based on:
    - Product line names
    - Color/variant information
    - Species classification
    - Dimensional and material specifications
  - Returns confidence scores (0-100) and matching rationale
- **Caching**: Implements JSON cache to avoid redundant API calls
- **Retry Logic**: Exponential backoff for rate-limited requests

### 3. Data Enrichment Phase
- Matches images with products based on confidence threshold (configurable, default: 50%)
- Downloads and stores matched images locally
- Generates enriched CSV with:
  - Original client data
  - Matched product information
  - Image URLs and local paths
  - Match confidence percentages
  - Matching rationale

### 4. Output Generation
- **Main Output**: `output/wfs_client_data_with_images.csv`
  - Contains all client data plus matching results
  - Additional columns: matched_product, matched_variant, match_percent, image paths
- **Match Report**: `output/match_report.csv`
  - Summary report with SKU, product names, and match statistics
- **Images Directory**: `output/images/`
  - Downloaded product images named by SKU

## Architecture

```
wfswholesale/
  spiders/
    wfs.py          Web scraper for WFS Wholesale catalog
  items.py          Scrapy item definitions
  settings.py       Scrapy configuration (politeness, async settings)
  pipelines.py      Image pipeline for Scrapy
  middlewares.py    Request/response middleware
  requirements.txt  Scrapy dependencies

match_images_gemini.py      Core matching engine using Google Gemini
run_pipeline.py             Main orchestrator script
config.json                 Configuration (model, batch size, confidence threshold)
requirements.txt            Root dependencies (google-genai, scrapy)
```

## Configuration

Edit `config.json` to customize behavior:

```json
{
  "match_column_name": "name",
  "gemini": {
    "model": "gemini-2.5-flash",
    "batch_size": 15,
    "min_confidence": 50
  }
}
```

- **match_column_name**: CSV column used for matching (case-insensitive)
- **model**: Gemini model version
- **batch_size**: Products processed per API call
- **min_confidence**: Minimum score (0-100) to consider a match valid

## Installation and Setup

### Prerequisites
- Python 3.8+
- Google Gemini API key

### Installation

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt
pip install -r wfswholesale/requirements.txt

# Set environment variables
export GEMINI_API_KEY="your-api-key-here"
# or create .env file with: GEMINI_API_KEY=your-api-key-here
```

## Usage

### Full Pipeline Execution

```bash
python run_pipeline.py
```

**Options:**
- `--config CONFIG_PATH`: Specify configuration file (default: config.json)
- `--match-column COLUMN`: Override match column from config
- `--refresh`: Ignore cache and re-run all Gemini matching
- `--skip-scrape`: Skip web scraping phase, use existing scraped data

### Standalone Components

```bash
# Run only web scraping
python -m scrapy crawl wfs

# Run only matching (skip scraping)
python run_pipeline.py --skip-scrape

# Rebuild outputs from cache without API calls
python match_images_gemini.py --rebuild-only

# Retry previously unmatched items
python match_images_gemini.py --retry-unmatched
```

## Output Example

| SKU | name | matched_product | matched_variant | match_percent | match_status | Image Path |
|-----|------|-----------------|-----------------|---------------|--------------|-----------|
| 12345 | American Dream Portage Glacier | Florence XL | Portage Glacier | 99 | matched | 12345.jpg |
| 12346 | Unknown Product | | | 0 | unmatched | |

## Performance Metrics

Based on test run:
- **Total Products**: 273
- **Successfully Matched**: 215 (78.8%)
- **Low Confidence**: 0
- **Unmatched**: 58 (21.2%)
- **Average Confidence**: 99.5%
- **API Calls**: 18 batches
- **Cache Hits**: 15

## Technical Specifications

### Dependencies
- **google-genai** (≥1.0.0): Google Gemini API client
- **scrapy** (≥2.11.0): Web scraping framework
- **pandas**: Data manipulation
- **rapidfuzz**: Fuzzy string matching
- **python-dotenv**: Environment configuration
- **requests**: HTTP library for image downloads

### API Integration
- Uses Google Gemini for intelligent product matching
- Implements structured JSON responses with confidence scoring
- Handles rate limiting with adaptive backoff

### Error Handling
- Missing SKU detection
- API request retry logic (up to 5 attempts)
- Image download error recovery
- Cache persistence for fault tolerance

## License

Unlicensed (Proprietary)

## Support

For issues or questions, contact the project maintainer.
