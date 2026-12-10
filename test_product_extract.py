"""Focused regression tests for numeric product extraction and provenance."""
import json
import unittest

from bs4 import BeautifulSoup

import platform_extract as adapters
from platform_extract import _json_value
from product_extract import amount, fields


def embedded_assignment(name, value):
    return '<script>window.' + name + ' = ' + json.dumps(value, ensure_ascii=False) + ';</script>'


def jsonld(value):
    return '<script type="application/ld+json">' + json.dumps(value, ensure_ascii=False) + '</script>'


class AmountTests(unittest.TestCase):
    def test_amount_accepts_only_plain_finite_decimal_values(self):
        for value, expected in (("0", "0"), ("19.90", "19.90"), (123, "123"), (12.3456, "12.3456")):
            with self.subTest(value=value):
                self.assertEqual(amount(value), expected)

    def test_amount_rejects_currency_text_non_numbers_and_invalid_decimals(self):
        for value in (None, True, False, "", "  ", "¥19.90", "19,90", "-1", ".99", "19.99999", "1e3", float("inf"), float("nan")):
            with self.subTest(value=value):
                self.assertEqual(amount(value), "")


class MobileProductTests(unittest.TestCase):
    def extract(self, html, wanted="123"):
        return fields(BeautifulSoup(html, "html.parser"), wanted, _json_value)

    def test_matching_item_only_extracts_real_price_attributes_and_image(self):
        document = {
            "item": {"skuId": "123", "skuName": "示例手机", "brandName": "品牌甲", "model": "M-1", "color": "黑色", "imageurl": "//img.example/item.jpg"},
            "priceFloor": {"price": "1999.00"},
        }
        result = self.extract(embedded_assignment("_itemOnly", document))
        self.assertEqual(result["title"], "示例手机")
        self.assertEqual(result["price"], "1999.00")
        self.assertEqual(result["priceState"], "available")
        self.assertEqual(result["attributes"], {"brandName": "品牌甲", "model": "M-1", "color": "黑色"})
        self.assertEqual(result["images"], ["https://img.example/item.jpg"])
        self.assertEqual(result["source"], "jd-mobile-state")

    def test_nonmatching_sku_cannot_supply_title_price_or_attributes(self):
        document = {"item": {"skuId": "999", "skuName": "其他商品", "model": "OTHER"}, "price": {"p": "0.01"}}
        result = self.extract(embedded_assignment("_itemOnly", document))
        self.assertEqual(result, {})

    def test_item_info_matching_sku_supplies_full_title_and_price(self):
        document = {"product": {"skuId": 123, "skuName": "完整商品标题"}, "price": {"p": "88.50"}}
        result = self.extract(embedded_assignment("_itemInfo", document))
        self.assertEqual(result["title"], "完整商品标题")
        self.assertEqual(result["price"], "88.50")
        self.assertEqual(result["priceState"], "available")

    def test_non_numeric_price_is_masked_instead_of_fabricated(self):
        document = {"item": {"skuId": "123", "skuName": "商品"}, "price": {"p": "登录后查看"}}
        result = self.extract(embedded_assignment("_itemOnly", document))
        self.assertNotIn("price", result)
        self.assertEqual(result["priceState"], "masked")

    def test_explicit_login_condition_is_preserved_without_price(self):
        document = {
            "item": {"skuId": "123", "skuName": "商品", "model": "A1"},
            "price": {"p": ""},
            "commonInfo": {"urgeLogin": True, "priceLoginText": "登录后查看价格"},
        }
        result = self.extract(embedded_assignment("_itemOnly", document))
        self.assertNotIn("price", result)
        self.assertEqual(result["priceState"], "login_required")
        self.assertEqual(result["attributes"], {"model": "A1"})


class ProductProvenanceTests(unittest.TestCase):
    def analyze_jd(self, body):
        return adapters.analyze_platform(body, "https://item.jd.com/123.html", "https://item.jd.com/123.html", 200)

    def test_mobile_state_without_title_does_not_relabel_dom_title(self):
        body = '''<meta property="og:url" content="https://item.jd.com/123.html">
        <link rel="canonical" href="https://item.jd.com/123.html">
        <h1 class="sku-name">DOM商品标题</h1><span class="p-price"><span class="price">19.90</span></span>
        <script>window._itemOnly={"item":{"skuId":"123"},"price":{"p":"29.90"}};</script>'''
        result = self.analyze_jd(body)
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["title"], "DOM商品标题")
        self.assertEqual(result["data"]["titleSource"], "product-dom")
        self.assertEqual(result["data"]["price"], "29.90")

    def test_mobile_state_title_is_attributed_when_it_supplies_the_title(self):
        body = '''<meta property="og:url" content="https://item.jd.com/123.html">
        <link rel="canonical" href="https://item.jd.com/123.html">
        <script>window._itemInfo={"product":{"skuId":"123","skuName":"移动端商品标题"},"price":{"p":"29.90"}};</script>'''
        result = self.analyze_jd(body)
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["title"], "移动端商品标题")
        self.assertEqual(result["data"]["titleSource"], "jd-mobile-state")

    def test_linked_jsonld_product_description_counts_as_attributed_details(self):
        body = jsonld({
            "@type": "Product",
            "url": "https://item.jd.com/123.html",
            "sku": "123",
            "name": "结构化商品标题",
            "description": "与目标商品关联的规格详情",
            "offers": {"availability": "https://schema.org/InStock"},
        })
        result = self.analyze_jd(body)
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["titleSource"], "jsonld-product")
        self.assertEqual(result["data"]["description"], "与目标商品关联的规格详情")
        self.assertEqual(result["data"]["descriptionSource"], "jsonld-product")
        self.assertEqual(result["data"]["availability"], "https://schema.org/InStock")

    def test_unlinked_jsonld_product_description_does_not_count_as_target_content(self):
        body = jsonld({
            "@type": "Product",
            "url": "https://item.jd.com/999.html",
            "sku": "999",
            "name": "其他商品标题",
            "description": "其他商品描述",
            "offers": {"price": "10.00"},
        })
        result = self.analyze_jd(body)
        self.assertNotEqual(result["state"], "content")
        self.assertNotEqual(result["data"].get("description"), "其他商品描述")
        self.assertNotIn("price", result["data"])

    def test_unattributed_dom_description_still_needs_price_or_attributes(self):
        body = '''<meta property="og:url" content="https://item.jd.com/123.html">
        <link rel="canonical" href="https://item.jd.com/123.html">
        <h1 class="sku-name">DOM商品标题</h1><div class="attributes-list">包装说明</div>'''
        result = self.analyze_jd(body)
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["descriptionSource"], "product-dom")


if __name__ == "__main__":
    unittest.main()
