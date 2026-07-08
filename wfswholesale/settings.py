BOT_NAME = "wfswholesale"

SPIDER_MODULES = ["wfswholesale.spiders"]
NEWSPIDER_MODULE = "wfswholesale.spiders"

ROBOTSTXT_OBEY = False

# Be a reasonably polite scraper.
DOWNLOAD_DELAY = 0.5
CONCURRENT_REQUESTS_PER_DOMAIN = 4

REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
FEED_EXPORT_ENCODING = "utf-8-sig"
