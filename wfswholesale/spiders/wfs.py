import re
from datetime import datetime
from urllib.parse import urljoin
from collections import defaultdict

from scrapy import Request, Spider


class WfsSpider(Spider):
    name = "wfs"
    start_urls = ["https://www.wfswholesale.com/"]
    base_url = "https://www.wfswholesale.com/"

    custom_settings = {
        "FEEDS": {
            f"scraped_data/wfs_scraped_data.csv": {"format": "csv", "overwrite": True,}, },

    }

    headers = {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "accept-language": "en-US,en;q=0.9",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/149.0.0.0 Safari/537.36 Edg/149.0.0.0"
        ),
    }

    def parse(self, response):
        categories = response.css("#navlist a.wsite-menu-item::attr(href)").getall()[1:9]

        for category in categories:
            yield Request(url=urljoin(response.url, category), headers=self.headers, callback=self.parse_category,)
            # yield Request(url="https://www.wfswholesale.com/engineered-hardwood.html", headers=self.headers, callback=self.parse_category,)

    def parse_category(self, response):
        category = response.css('meta[property="og:title"]::attr(content)').get('').strip()

        if response.url == "https://www.wfswholesale.com/adhesives.html":
            section_blocks = response.css('#main .wsite-section-elements')
            if section_blocks:
                for section in section_blocks:
                    name = ''.join(section.css('strong font::text').getall()).strip()
                    imgs = section.css('img::attr(src)').getall()

                    if imgs:
                        for img in imgs:
                            yield {
                                "product": name,
                                "variant": None,
                                "category": category,
                                "species": None,
                                "specs": None,
                                "image_url": urljoin(self.base_url, img),
                            }
                    else:
                        yield {
                            "product": name,
                            "variant": None,
                            "category": category,
                            "species": None,
                            "specs": None,
                            "image_url": None,
                        }

                return  # ✅ stop here for this layout

        blocks = response.css(
            '#main .paragraph, '
            '#main div.imageGallery, '
            '#main h2.wsite-content-title'
        )

        def col_key(block):
            idx = block.xpath(
                'count(ancestor::td[contains(concat(" ", normalize-space(@class), " "), '
                '" wsite-multicol-col ")][1]/preceding-sibling::td)'
            ).get()
            return int(float(idx)) if idx else 0

        columns = defaultdict(list)
        for block in blocks:
            columns[col_key(block)].append(block)

        for col_blocks in columns.values():
            current_product = None
            pending = []

            for block in col_blocks:
                raw_text = ' '.join(t.strip() for t in block.css('*::text').getall() if t.strip())
                is_spec_like = any(k in raw_text for k in
                                   ('Species', 'Specs:', 'Square Feet', 'Colors Available'))

                if not is_spec_like:
                    name = (
                            ''.join(block.css('.wsite-content-title *::text').getall()).strip() or
                            ''.join(block.css('strong *::text').getall()).strip() or
                            ''.join(block.css('font *::text').getall()).strip() or
                            block.css('font::text').get()
                    )

                    name = name.replace('\xa0', ' ').replace('\u200b', '').strip() if name else ''

                    if name:
                        yield from pending
                        pending = []
                        current_product = name

                        # ✅ fallback for non-gallery flow pages
                        if not any("imageGallery" in b.attrib.get("class", "") for b in col_blocks):
                            yield {
                                "product": current_product,
                                "variant": None,
                                "category": category,
                                "species": None,
                                "specs": None,
                                "image_url": None,
                            }

                if block.root.tag == "div" and "paragraph" in block.attrib.get("class", "") and "Species" in raw_text:
                    # exact Species value only — stops at the next label, never spills past it
                    species_match = block.xpath(
                        './/strong[contains(normalize-space(.), "Species")]/following-sibling::text()[1] | '
                        './/strong[contains(normalize-space(.), "Species")]/following-sibling::*[1]/text()'
                    ).get('')
                    # exact Specs/Size value only — stops at whichever label comes next
                    specs_match = re.search(
                        r"(?:Specs|Size)\s*:\s*(.*?)(?=\s*(?:Square Feet|Colors Available|Species|Detailed Specifications|$))",
                        raw_text, re.I
                    )

                    species = None
                    if species_match:
                        val = species_match.replace('\xa0', ' ').replace(':', '').strip()
                        if len(val) < 80:
                            species = val

                    specs = None
                    if specs_match:
                        val = specs_match.group(1).replace('\xa0', ' ').replace('\u200b', '').strip()
                        val = re.sub(r'\s+', ' ', val)
                        if len(val) < 80:
                            specs = val

                    for item in pending:
                        if species:
                            item["species"] = species
                        if specs:
                            item["specs"] = specs
                    yield from pending
                    pending = []
                    continue

                if block.root.tag == "div" and "imageGallery" in block.attrib.get("class", ""):
                    for img in block.css('img'):
                        image_url = img.attrib.get("src", "")
                        variant_name = img.xpath('ancestor::a[1]/@title').get()
                        pending.append({
                            "product": current_product,
                            "variant": variant_name,
                            "category": category,
                            "species": None,
                            "specs": None,
                            "image_url": urljoin(self.base_url, image_url) if image_url else None,
                        })

                # ✅ extra fallback: images inside paragraph (keeps your logic safe)
                if block.root.tag == "div" and "paragraph" in block.attrib.get("class", ""):
                    imgs = block.css('img')
                    for img in imgs:
                        image_url = img.attrib.get("src", "")
                        pending.append({
                            "product": current_product,
                            "variant": None,
                            "category": category,
                            "species": None,
                            "specs": None,
                            "image_url": urljoin(self.base_url, image_url) if image_url else None,
                        })
