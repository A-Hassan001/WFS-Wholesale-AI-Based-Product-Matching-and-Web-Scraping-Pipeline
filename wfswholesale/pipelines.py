# useful for handling different item types with a single interface

from itemadapter import ItemAdapter
from scrapy import Request
from scrapy.pipelines.images import ImagesPipeline


class WfsImagesPipeline(ImagesPipeline):

    def get_media_requests(self, item, info):
        for index, image_url in enumerate(item["ImagesURL"], start=1):
            try:
                yield Request(image_url, meta={'index': index}, dont_filter=True)
            except:
                p = ''

    def file_path(self, request, response=None, info=None, *, item=None):
        sku = item['SKU'].replace('/', '__')
        index = request.meta['index']
        filename = f'{sku}_{index}.jpg'

        return filename

class WfsImagesPipeline2:
    def process_item(self, item, spider):
        item['Image Path'] = ', '.join([f"images/{img.get('path')}" for img in item.get('images', [])])

        try:
            item.pop('images')
            item.pop('Images_URL')
        except:
            pass

        return item