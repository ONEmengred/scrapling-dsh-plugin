"""Public-page fixtures, not claims of successful live platform access."""
import json
import unittest
from urllib.parse import quote
from unittest.mock import patch

from bs4 import BeautifulSoup
from scrapling.engines.toolbelt.custom import Response

import platform_extract as adapters
import worker


WECHAT = '''<title>公众号文章</title><h1 id="activity-name">测试文章</h1>
<span id="js_author_name">作者甲</span><a id="js_name">测试公众号</a>
<div id="js_content" style="visibility:hidden"><p>真实正文</p><p>第二段</p><img data-src="/cover.jpg"></div>
<script>var ct = '1796650000';</script>'''
WEIBO = '''<title>微博正文</title><meta property="og:url" content="https://weibo.com/2/detail/123"><main><section><a class="card__name_q1">作者乙</a>
<div class="detail__htmlText_newHash"><p>目标微博全文</p><p>第二段</p></div></section>
<section><div class="detail__htmlText_recommend">推荐微博不应混入</div></section></main>
<script type="application/ld+json">{"@type":"Article","name":"目标标题","description":"仅摘要","datePublished":"2026-12-03 11:10:01","author":{"name":"作者乙"}}</script>'''


def script(value, attributes='type="application/json"'):
    return '<script ' + attributes + '>' + json.dumps(value, ensure_ascii=False) + '</script>'


class AdapterTests(unittest.TestCase):
    def analyze(self, name, body, path="", status=200, final=None):
        domain = adapters.HOSTS[name][0]
        url = "https://" + domain + path
        return adapters.analyze_platform(body, url, final or url, status)

    def test_platform_domain_boundary(self):
        self.assertEqual(adapters.platform_for("https://item.jd.com/123.html"), "jd")
        self.assertIsNone(adapters.platform_for("https://jd.com.example.org/123.html"))
        self.assertIsNone(adapters.platform_for("https://notzhihu.com/"))

    def test_wechat_hidden_body_author_account_and_timestamp(self):
        result = self.analyze("wechat", WECHAT, "/s/fixture")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "真实正文\n第二段")
        self.assertEqual(result["data"]["author"], "作者甲")
        self.assertEqual(result["data"]["account"], "测试公众号")
        self.assertEqual(result["data"]["publishedAt"], "1796650000")
        self.assertEqual(result["data"]["images"], ["https://mp.weixin.qq.com/cover.jpg"])

    def test_weibo_dynamic_class_and_recommendation_boundary(self):
        result = self.analyze("weibo", WEIBO, "/2/detail/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "目标微博全文\n第二段")
        self.assertNotIn("推荐", result["data"]["text"])
        self.assertEqual(result["data"]["publishedAt"], "2026-12-03 11:10:01")
        self.assertEqual(result["data"]["description"], "仅摘要")

    def test_zhihu_embedded_entity_matches_requested_answer(self):
        initial = {"initialState": {"entities": {"answers": {
            "999": {"id": 999, "content": "推荐回答", "author": {"name": "其他人"}},
            "123": {"id": 123, "content": "<p>目标回答</p><p>正文</p>", "author": {"name": "答主"}, "createdTime": 1700000000}
        }}}}
        result = self.analyze("zhihu", script(initial, 'id="js-initialData" type="text/json"'), "/question/55/answer/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "目标回答\n正文")
        self.assertEqual(result["data"]["author"], "答主")

    def test_mismatched_entity_or_homepage_is_not_requested_content(self):
        initial = {"answer": {"id": 999, "content": "推荐回答", "author": {"name": "其他人"}}}
        for path in ("/question/55/answer/123", "/"):
            with self.subTest(path=path):
                result = self.analyze("zhihu", script(initial), path)
                self.assertNotEqual(result["state"], "content")

    def test_xiaohongshu_undefined_is_not_evaluated_or_changed_in_text(self):
        body = '''<script>window.__INITIAL_STATE__={"note":{"noteDetailMap":{"abc":{"note":{"noteId":"abc","title":"笔记","desc":"保留 undefined 字样","user":{"nickname":"作者丙"},"unused":undefined}}}}};alert('never executed');</script>'''
        result = self.analyze("xiaohongshu", body, "/explore/abc")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "保留 undefined 字样")
        self.assertEqual(result["data"]["author"], "作者丙")
        self.assertIsNone(adapters._json_value('{"value": function(){return 1}}'))
        self.assertIsNone(adapters._json_value('{"value": NaN}'))
        self.assertIsNone(adapters._json_value('{"value": 1e999}'))

    def test_xiaohongshu_business_404_even_with_http_200(self):
        result = self.analyze("xiaohongshu", "<title>小红书 - 你访问的页面不见了</title>当前笔记暂时无法浏览", "/explore/abc", final="https://www.xiaohongshu.com/404?error_code=300031")
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["data"], {})

    def test_douyin_percent_state_prioritizes_video_over_app_config(self):
        state = {"app": {"tccConfig": {str(i): {"config": i} for i in range(13000)}}, "video": {"awemeDetail": {"aweme_id": "123", "desc": "视频说明正文", "author": {"nickname": "作者丁"}, "create_time": 1700000000}}}
        body = '<script id="RENDER_DATA" type="application/json">' + quote(json.dumps(state)) + '</script>'
        result = self.analyze("douyin", body, "/video/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "视频说明正文")
        self.assertEqual(result["data"]["author"], "作者丁")

    def test_douyin_rendered_caption_with_null_aweme_uses_target_dom(self):
        # Reduced from a native response: caption markup exists although the
        # streamed video props have aweme:null. No metadata becomes body text.
        caption = "科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网"
        url = "https://www.douyin.com/video/7650540226531717595"
        body = '<title>' + caption + ' - 抖音</title><link rel="canonical" href="' + url + '">'
        body += '<h1 class="p0KxhPuQ" style="display: inline;"><span><span></span><span><span class="m53pwJvW"><span><span>科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 </span></span><span><a href="//www.douyin.com/search/知识分享"><span>#知识分享</span></a></span><span> </span><span><a href="//www.douyin.com/search/涨知识"><span>#涨知识</span></a></span><span> </span><span><a href="//www.douyin.com/search/冷知识科普"><span>#冷知识科普</span></a></span><span> </span><span><a href="//www.douyin.com/search/火遍全网"><span>#火遍全网</span></a></span></span></span></span></h1>'
        body += script({"awemeId": "7650540226531717595", "aweme": None})
        result = self.analyze("douyin", body, "/video/7650540226531717595")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], caption)
        self.assertEqual(result["data"]["id"], "7650540226531717595")
        self.assertEqual(result["data"]["source"], "douyin-dom")
        self.assertNotIn("author", result["data"])

    def test_douyin_heading_requires_matching_page_identity(self):
        body = '<title>目标视频说明 - 抖音</title><h1><span>目标视频</span><span>说明</span></h1>'
        for marker in ('', '<link rel="canonical" href="https://www.douyin.com/video/999">'):
            with self.subTest(marker=marker):
                result = self.analyze("douyin", marker + body, "/video/123")
                self.assertNotEqual(result["state"], "content")
                self.assertNotIn("text", result["data"])

    def test_douyin_metadata_ambiguous_or_unrelated_heading_is_not_caption(self):
        head = '<title>目标视频说明 - 抖音</title><meta name="description" content="仅摘要"><link rel="canonical" href="https://www.douyin.com/video/123">'
        for body in ('', '<h1>推荐视频</h1>', '<h1>目标视频说明</h1><h1>推荐视频</h1>'):
            with self.subTest(body=body):
                result = self.analyze("douyin", head + body, "/video/123")
                self.assertNotEqual(result["state"], "content")
                self.assertNotIn("text", result["data"])

    def test_douyin_challenge_and_denial_override_matching_caption(self):
        body = '<title>目标视频说明 - 抖音</title><link rel="canonical" href="https://www.douyin.com/video/123"><h1>目标视频说明</h1>'
        for status, prefix, final, state in ((403, '', None, 'access_denied'), (200, '<title>安全验证</title>', None, 'challenge'), (200, '', 'https://www.douyin.com/verify/', 'challenge')):
            with self.subTest(status=status, final=final):
                result = self.analyze("douyin", prefix + body, "/video/123", status=status, final=final)
                self.assertEqual(result["state"], state)
                self.assertEqual(result["data"], {})

    def test_xiaohongshu_business_error_reason_does_not_claim_deletion(self):
        body = script({"noteId": "abc", "desc": "旧缓存不应当作当前正文"})
        result = self.analyze("xiaohongshu", body, "/explore/abc", final="https://www.xiaohongshu.com/404?error_code=300031")
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["data"], {})
        self.assertIn("300031", result["reason"])
        self.assertIn("does not establish", result["reason"])

    def test_douyin_configuration_is_shell_not_video(self):
        body = script({"app": {"pathname": "/video/123", "odin": {"user_is_auth": 0}}})
        self.assertEqual(self.analyze("douyin", body, "/video/123")["state"], "shell_only")

    def test_taobao_explicit_login_script_and_mobile_host(self):
        body = "<script>window._config_={action:'login',url:'https://login.taobao.com/path'};</script>"
        self.assertEqual(self.analyze("taobao", body, "/item.htm?id=123")["state"], "login_required")
        self.assertEqual(self.analyze("taobao", "<title>登录</title>", "/item.htm?id=123", final="https://login.m.taobao.com/")["state"], "login_required")

    def test_jd_jsonld_product_has_only_supplied_fields(self):
        body = script({"@type": "Product", "name": "示例商品", "sku": "123", "offers": {"price": "19.90", "priceCurrency": "CNY"}}, 'type="application/ld+json"')
        result = self.analyze("jd", body, "/123.html")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["price"], "19.90")
        self.assertEqual(result["data"]["currency"], "CNY")
        self.assertNotIn("availability", result["data"])
        self.assertNotIn("publishedAt", result["data"])

    def test_jd_compatibility_shell_and_sign_in_redirect(self):
        self.assertEqual(self.analyze("jd", "请您使用高版本浏览器" + script({"pageConfig": {"product": {"colorApiDomain": "example"}}}), "/123.html")["state"], "shell_only")
        result = self.analyze("jd", "<title>登录</title>", "/123.html", final="https://passport.jd.com/new/login.aspx")
        self.assertEqual(result["state"], "login_required")

    def test_weibo_detail_status_and_user_paths_keep_post_id(self):
        for path in ("/2/detail/123", "/status/123", "/12345/123"):
            with self.subTest(path=path):
                result = self.analyze("weibo", WEIBO, path)
                self.assertEqual(result["data"]["id"], "123")

    def test_weibo_unidentified_or_mismatched_dom_is_not_target_content(self):
        card = '<main><section><a class="card__name_x">Other author</a><div class="detail__htmlText_x">Unrelated recommendation</div></section></main>'
        wrong_state = script({"id": "999", "text": "Unrelated recommendation", "user": {"name": "Other author"}})
        markers = ('', '<meta property="og:url" content="https://weibo.com/2/detail/999">', '<link rel="canonical" href="https://weibo.com/12345/999">')
        for marker in markers:
            with self.subTest(marker=marker):
                result = self.analyze("weibo", marker + card + wrong_state, "/12345/123")
                self.assertNotEqual(result["state"], "content")
                self.assertNotIn("text", result["data"])

    def test_weibo_matching_state_can_supply_body_without_dom_identity(self):
        body = '<div class="WB_text">Recommended body</div>' + script({"idstr": "123", "text_raw": "Target body", "user": {"screen_name": "Target author"}})
        result = self.analyze("weibo", body, "/2/detail/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "Target body")
        self.assertEqual(result["data"]["source"], "weibo-state")

    def test_jsonld_recommendations_without_matching_identity_are_rejected(self):
        cases = (("zhihu", "/question/1/answer/123", {"@type": "Article", "articleBody": "RECOMMENDED"}),
                 ("jd", "/123.html", {"@type": "Product", "name": "Recommended", "sku": "999", "offers": {"price": "19.90"}}),
                 ("jd", "/123.html", {"@type": "Product", "name": "Unlinked", "offers": {"price": "19.90"}}))
        for name, path, entity in cases:
            with self.subTest(name=name, entity=entity):
                result = self.analyze(name, script(entity, 'type="application/ld+json"'), path)
                self.assertNotEqual(result["state"], "content")
                self.assertNotIn("text", result["data"])
                self.assertNotIn("price", result["data"])

    def test_matching_jsonld_article_body_is_supported(self):
        body = script({"@type": "Article", "url": "https://www.zhihu.com/question/1/answer/123", "articleBody": "目标正文"}, 'type="application/ld+json"')
        result = self.analyze("zhihu", body, "/question/1/answer/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "目标正文")

    def test_zhihu_dom_requires_target_answer_identity(self):
        recommendation = '<div class="AnswerItem" data-zop="999"><div class="RichText">RECOMMENDED</div></div>'
        result = self.analyze("zhihu", recommendation, "/question/1/answer/123")
        self.assertNotEqual(result["state"], "content")
        target = '''<div class="AnswerItem" data-zop='{"itemId":123}'><div class="RichText">目标正文</div></div>'''
        result = self.analyze("zhihu", recommendation + target, "/question/1/answer/123")
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["data"]["text"], "目标正文")

    def test_quoted_taobao_login_config_is_explicit(self):
        body = '<script>window._config_={"action":"login","url":"https://login.taobao.com/"};</script>'
        self.assertEqual(self.analyze("taobao", body, "/item.htm?id=123")["state"], "login_required")
        unrelated = '<script>var other={"action":"login"};</script>'
        self.assertNotEqual(self.analyze("taobao", unrelated, "/item.htm?id=123")["state"], "login_required")

    def test_real_article_can_quote_error_and_challenge_messages(self):
        for quote_text in ("请通过验证", "请完成安全验证", "内容不存在", "访问过于频繁"):
            with self.subTest(quote_text=quote_text):
                result = self.analyze("wechat", WECHAT.replace("真实正文", quote_text), "/s/fixture")
                self.assertEqual(result["state"], "content")
                self.assertIn(quote_text, result["data"]["text"])

    def test_metadata_is_not_body(self):
        body = '<meta property="og:title" content="只有标题"><meta name="description" content="只有摘要">'
        result = self.analyze("zhihu", body, "/question/55/answer/123")
        self.assertEqual(result["state"], "metadata_only")
        self.assertNotIn("text", result["data"])

    def test_obstacles_override_even_embedded_body(self):
        for status, body, expected in ((403, WECHAT, "access_denied"), (429, WECHAT, "access_denied"), (401, WECHAT, "login_required"), (200, "<title>安全验证</title>" + WECHAT, "challenge"), (404, WECHAT, "unavailable")):
            with self.subTest(status=status, expected=expected):
                result = self.analyze("wechat", body, "/s/fixture", status=status)
                self.assertEqual(result["state"], expected)
                self.assertEqual(result["data"], {})

    def test_article_mentions_login_without_becoming_a_login_page(self):
        result = self.analyze("wechat", WECHAT.replace("真实正文", "请登录工具后查看使用说明"), "/s/fixture")
        self.assertEqual(result["state"], "content")


class WorkerAdapterTests(unittest.TestCase):
    def fetch(self, body=WECHAT, url="https://mp.weixin.qq.com/s/fixture", status=200, final=None, **options):
        response = Response(final or url, body, status, "fixture", {}, {"Content-Type": "text/html; charset=utf-8"}, {}, _log=False)
        with patch.object(worker, "fetch_response", return_value=response):
            return worker.dispatch({"url": url, **options})

    def assert_budget(self, result, maximum):
        payload = result["data"] if "data" in result else result.get("items", [])
        self.assertLessEqual(len(worker.compact(payload)) + len(worker.compact(result["title"])), maximum)

    def test_native_schema_defaults_produce_structured_platform_fields(self):
        result = self.fetch()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["platform"]["state"], "content")
        self.assertEqual(result["data"]["text"], "真实正文\n第二段")
        self.assertNotIn("data", result["platform"])
        self.assertNotIn("items", result)
        self.assertFalse(result["truncated"])

    def test_platform_budgets_include_data_and_title_for_text_and_markdown(self):
        for fmt in ("text", "markdown"):
            for maximum in (100, 500, 2000):
                with self.subTest(fmt=fmt, maximum=maximum):
                    body = WECHAT.replace("真实正文", '中\\"\n' * 1200)
                    result = self.fetch(body=body, format=fmt, maxChars=maximum)
                    self.assertTrue(result["ok"], result)
                    self.assert_budget(result, maximum)
                    self.assertTrue(result["truncated"])
        result = self.fetch(maxItems=2)
        self.assertLessEqual(len(result["data"]), 2)
        self.assertTrue(result["truncated"])

    def test_explicit_selectors_and_raw_html_remain_available(self):
        result = self.fetch(css="#js_content")
        self.assertEqual(result["items"], ["真实正文\n第二段"])
        self.assertEqual(result["platform"]["state"], "content")
        raw = self.fetch(format="html", maxChars=2000)
        self.assertEqual(raw["items"], [WECHAT])
        self.assert_budget(raw, 2000)

    def test_business_error_is_false_and_debug_html_is_retained(self):
        body = "<title>兼容性说明</title>请您使用高版本浏览器<script>var pageConfig={};</script>"
        result = self.fetch(body, "https://item.jd.com/123.html", format="html")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["platform"]["state"], "shell_only")
        self.assertEqual(result["error"]["code"], "PLATFORM_SHELL_ONLY")
        self.assertEqual(result["items"], [body])

    def test_http_error_preserves_status_and_platform_state(self):
        result = self.fetch(status=403)
        self.assertFalse(result["ok"])
        self.assertEqual(result["platform"]["state"], "access_denied")
        self.assertEqual(result["error"]["code"], "HTTP_ERROR")

    def test_json_mode_keeps_original_semantics_on_platform_host(self):
        result = self.fetch('{"data": [1, 2], "ok": true}', "https://www.zhihu.com/api/fixture", format="json")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"], {"data": [1, 2], "ok": True})
        self.assertNotIn("platform", result)
        self.assertEqual(self.fetch(format="json")["error"]["code"], "INVALID_JSON")

    def test_full_public_xiaohongshu_share_query_is_preserved(self):
        url = "https://www.xiaohongshu.com/explore/abc?xsec_token=public-share-fixture&xsec_source=pc_share"
        body = script({"noteId": "abc", "desc": "离线笔记正文"})
        response = Response(url, body, 200, "fixture", {}, {"Content-Type": "text/html"}, {}, _log=False)
        with patch.object(worker, "fetch_response", return_value=response) as fetch:
            result = worker.dispatch({"url": url})
        self.assertEqual(fetch.call_args.args[0]["url"], url)
        self.assertEqual(result["data"]["id"], "abc")
        self.assertEqual(result["data"]["text"], "离线笔记正文")
        self.assertTrue(result["ok"])

    def test_generic_host_preserves_existing_text_result(self):
        result = self.fetch("<title>Generic</title><p>通用正文</p>", "https://example.org/")
        self.assertTrue(result["ok"])
        self.assertEqual(result["items"], ["Generic\n通用正文"])
        self.assertNotIn("platform", result)


if __name__ == "__main__":
    unittest.main()
