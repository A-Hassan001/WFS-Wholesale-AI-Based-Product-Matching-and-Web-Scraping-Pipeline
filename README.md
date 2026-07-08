# WFS Wholesale AI-Based Product Matching and Web Scraping Pipeline

## Overview

This project implements an automated pipeline for matching client product data with web-scraped catalog data using Google Gemini AI. The system enriches client CSV files with product images, variants, specifications, and confidence scores for effective product matching.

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

match_images_gemini.py      Core matching engine using Google Gemini
run_pipeline.py             Main orchestrator script
input/
  config.json                 Configuration (model, batch size, confidence threshold)
  wfs_client_data.csv        Client product data (input)
scraped_data/
  wfs_scraped_data.csv       Scraped WFS catalog (output from scraper)
output/
  wfs_client_data_with_images.csv  Enriched client data with matches
  match_report.csv           Summary report
  images/                    Downloaded product images
  gemini_match_cache.json    API response cache for efficiency
requirements.txt            Dependencies
```

## Configuration

Create `input/config.json` to customize behavior:

```json
{
  "match_column_name": "name",
  "gemini": {
    "model": "gemini-2.5-flash",
    "batch_size": 15,
    "min_confidence": 50
  },
  "gemini_api_key": "your-api-key-here"
}
```

**Configuration Options:**
- **match_column_name**: CSV column used for matching (case-insensitive)
- **model**: Gemini model version
- **batch_size**: Products processed per API call
- **min_confidence**: Minimum score (0-100) to consider a match valid
- **gemini_api_key**: Your Google Gemini API key (can also use environment variable)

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

# Create input directory and config file
mkdir -p input
# Then create input/config.json with your API key (see Configuration section above)

# Place your client data at:
# input/wfs_client_data.csv
```

**Alternative: Environment Variable**
If you prefer not to store the API key in `config.json`, set it as an environment variable:
```bash
export GEMINI_API_KEY="your-api-key-here"
```

## Usage

### Full Pipeline Execution

```bash
python run_pipeline.py
```

**Command-line Options:**
- `--config CONFIG_PATH`: Specify configuration file (default: `input/config.json`)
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

# Refresh all matches (ignore cache)
python match_images_gemini.py --refresh
```

## Output Example

| SKU | name | matched_product | matched_variant | match_percent | match_status | Image Path |
|-----|------|-----------------|-----------------|---------------|--------------|-----------|
| 12345 | American Dream Portage Glacier | Florence XL | Portage Glacier | 99 | matched | 12345.jpg |
| 12346 | Unknown Product | | | 0 | unmatched | |

## Performance Metrics

Based on recent test run:
- **Total Products**: 273
- **Successfully Matched**: 215 (78.8%)
- **Low Confidence**: 0
- **Unmatched**: 58 (21.2%)
- **Average Confidence**: 99.5%
- **API Calls**: 18 batches
- **Cache Hits**: 15

## Technical Specifications

### Dependencies
- **Scrapy** (2.12.0): Web scraping framework
- **google-genai** (via genai module): Google Gemini API client
- **requests** (2.34.2): HTTP library for image downloads
- **itemadapter** (0.10.0): Scrapy item adaptation
- **protobuf** (7.35.1): Protocol buffer support

### API Integration
- Uses Google Gemini for intelligent product matching
- Implements structured JSON responses with confidence scoring
- Handles rate limiting with adaptive backoff
- Caches results to minimize API calls

### Error Handling
- Missing SKU detection
- API request retry logic (up to 5 attempts with exponential backoff)
- Image download error recovery
- Cache persistence for fault tolerance
- JSON parsing validation with descriptive error messages

## Recent Updates (July 2026)

### Configuration Management
- **Config file moved** to `input/config.json` (was in root)
- **API key now stored in config** instead of only environment variables
- **Better error handling** for missing config and API keys
- **Config object passed** through function chain for cleaner dependency management

### Code Improvements
- Removed deprecated python-dotenv dependency
- Cleaned up unused code and comments
- Added JSON parsing error handling with detailed error messages
- Updated all requirements with pinned versions
- Improved code clarity and maintainability

## Troubleshooting

### Missing config.json
Ensure `input/config.json` exists with your Gemini API key before running:
```bash
mkdir -p input
cat > input/config.json << 'EOF'
{
  "match_column_name": "name",
  "gemini": {
    "model": "gemini-2.5-flash",
    "batch_size": 15,
    "min_confidence": 50
  },
  "gemini_api_key": "your-api-key-here"
}
EOF
```

### Rate Limiting
The pipeline implements automatic backoff and retry logic. If you encounter rate limits:
- Reduce `batch_size` in config.json
- Increase `min_confidence` to skip borderline matches
- Use cache by not specifying `--refresh`

### Image Download Issues
If images fail to download:
- Check image URLs in the scraped data
- Verify network connectivity
- Check `output/` directory permissions

## Author

- **Name:** A-Hassan001
- **Status:** Active and Maintained
- **Repository:** https://github.com/A-Hassan001/WFS-Wholesale-AI-Based-Product-Matching-and-Web-Scraping-Pipeline
