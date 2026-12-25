"""隔离的本地集成测试；不访问公开网络或浏览器。

运行：../venv/Scripts/python.exe -B -m unittest -v test_worker.py
设置 SCRAPLING_TEST_BROWSERS=1 可测试真实浏览器与 stealth JavaScript。
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import worker

HTML = '''<!doctype html><html><head><title>Fixture 示例</title><style>.hidden{color:red}</style></head>
<body><h1>Local fixture</h1><main><p class="row">Alpha <b>bold</b></p><p class="row">Beta 中文</p>
<a href="/target" data-note="nice">Example link</a><div id="large">{large}</div>
<div id="js">before</div><script>setTimeout(() => document.querySelector('#js').textContent = 'after JS', 25);</script>
</main></body></html>'''.replace("{large}", "Q" * 1500)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/html")
            self.end_headers()
            return
        if self.path == "/slow":
            time.sleep(1.4)
        status, mime, body = 200, "text/html; charset=utf-8", HTML
        if self.path == "/json":
            mime, body = "application/json", worker.compact({"name": "fixture 中文", "rows": [1, 2, 3], "active": True, "none": None})
        elif self.path == "/json-large":
            mime, body = "application/json", worker.compact({"rows": [{"value": '中\\"\n' * 250, "n": i} for i in range(10)], "tail": "done"})
        elif self.path == "/json-items":
            mime, body = "application/json", worker.compact(list(range(20)))
        elif self.path == "/json-scalar":
            mime, body = "application/json", '"scalar 中文"'
        elif self.path == "/json-invalid":
            mime, body = "application/json", '{"value": NaN}'
        elif self.path == "/json-overflow":
            mime, body = "application/json", '{"value": 1e999}'
        elif self.path == "/headers":
            mime, body = "application/json", worker.compact({"custom": self.headers.get("X-Fixture")})
        elif self.path == "/missing":
            status, body = 404, "<h1>Fixture missing</h1>"
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        try:
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def log_message(self, *args):
        pass


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        if cls.thread.is_alive():
            raise AssertionError("夹具服务器未停止")

    def fetch(self, path="/html", **options):
        result = worker.dispatch({"op": "fetch", "url": self.base + path, "timeoutMs": 3000, **options})
        return result

    def assert_ok(self, result):
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], 200)

    def assert_budget(self, result, maximum):
        payload = result.get("data") if "data" in result else result.get("items", [])
        self.assertLessEqual(len(worker.compact(payload)) + len(worker.compact(result.get("title", ""))), maximum)

    def test_text_uses_descendants_and_omits_script_style(self):
        result = self.fetch(css="main")
        self.assert_ok(result)
        self.assertIn("Alpha\nbold", result["items"][0])
        self.assertIn("Beta 中文", result["items"][0])
        self.assertNotIn("setTimeout", result["items"][0])
        self.assertEqual(result["title"], "Fixture 示例")
        self.assertFalse(result["truncated"])

    def test_default_operation_is_fetch(self):
        self.assert_ok(worker.dispatch({"url": self.base + "/html", "css": "h1"}))

    def test_css_text_nodes(self):
        result = self.fetch(css="p.row::text")
        self.assert_ok(result)
        self.assertEqual(result["items"], ["Alpha", "Beta 中文"])
        self.assertEqual(result["matchedCount"], 2)

    def test_css_attribute_pseudo_element(self):
        self.assertEqual(self.fetch(css="a::attr(href)")["items"], ["/target"])

    def test_attribute_option(self):
        self.assertEqual(self.fetch(css="a", attribute="data-note")["items"], ["nice"])

    def test_xpath_text_and_attribute(self):
        self.assertEqual(self.fetch(xpath="//p[@class='row']/text()")["items"], ["Alpha", "Beta 中文"])
        self.assertEqual(self.fetch(xpath="//a/@href")["items"], ["/target"])

    def test_xpath_string_scalar(self):
        self.assertEqual(self.fetch(xpath="string(//a/@href)")["items"], ["/target"])

    def test_selector_empty_is_empty_array(self):
        result = self.fetch(css=".absent")
        self.assert_ok(result)
        self.assertEqual(result["items"], [])
        self.assertEqual(result["matchedCount"], 0)
        self.assertFalse(result["truncated"])

    def test_html_body_is_raw_and_selected_html_has_tags(self):
        result = self.fetch(format="html")
        self.assert_ok(result)
        self.assertEqual(result["items"], [HTML])
        self.assertIn('<p class="row">Alpha <b>bold</b></p>', self.fetch(format="html", css="p")["items"])

    def test_markdown_selected_content(self):
        result = self.fetch(format="markdown", css="main")
        self.assert_ok(result)
        self.assertIn("**bold**", result["items"][0])
        self.assertIn("[Example link](/target)", result["items"][0])
        self.assertNotIn("setTimeout", result["items"][0])

    def test_json_preserves_types(self):
        result = self.fetch("/json", format="json")
        self.assert_ok(result)
        self.assertEqual(result["data"], {"name": "fixture 中文", "rows": [1, 2, 3], "active": True, "none": None})
        self.assertFalse(result["truncated"])
        self.assertEqual(self.fetch("/json-scalar", format="json")["data"], "scalar 中文")

    def test_json_invalid_has_structured_error_and_no_html(self):
        for path in ("/html", "/json-invalid", "/json-overflow"):
            with self.subTest(path=path):
                result = self.fetch(path, format="json")
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "INVALID_JSON")
                self.assertNotIn("items", result)
                self.assertNotIn("data", result)

    def test_total_text_budget_and_item_limit(self):
        result = self.fetch(css="p, #large", maxChars=100, maxItems=2)
        self.assert_ok(result)
        self.assert_budget(result, 100)
        self.assertEqual(result["matchedCount"], 3)
        self.assertEqual(len(result["items"]), 2)
        self.assertTrue(result["truncated"])
        result = self.fetch(css="#large", maxChars=100)
        self.assert_budget(result, 100)
        self.assertTrue(result["truncated"])

    def test_json_budget_accounts_for_escapes_and_keeps_structure(self):
        result = self.fetch("/json-large", format="json", maxChars=100)
        self.assert_ok(result)
        self.assertTrue(result["truncated"])
        self.assert_budget(result, 100)
        self.assertIsInstance(result["data"]["rows"], list)
        self.assertIsInstance(result["data"]["rows"][0]["value"], str)
        self.assertEqual(json.loads(worker.compact(result["data"])), result["data"])

    def test_json_item_limit(self):
        result = self.fetch("/json-items", format="json", maxItems=3)
        self.assertEqual(result["data"], [0, 1, 2])
        self.assertEqual(result["matchedCount"], 20)
        self.assertTrue(result["truncated"])

    def test_redirect_reports_final_url_and_status(self):
        from scrapling.engines.toolbelt.custom import Response
        # curl_cffi 0.17 会阻止跳转到 loopback；保持该保护，
        # 使用最终 Response 测试 worker 对最终 URL 的传递。
        response = Response(self.base + "/html", HTML, 200, "OK", {}, {"Content-Type": "text/html; charset=utf-8"}, {}, _log=False)
        with patch.object(worker, "fetch_response", return_value=response):
            result = self.fetch("/redirect", css="h1")
        self.assert_ok(result)
        self.assertEqual(result["url"], self.base + "/html")
        self.assertEqual(result["items"], ["Local fixture"])

    def test_private_redirect_keeps_upstream_protection(self):
        result = self.fetch("/redirect", css="h1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "FETCH_FAILED")
        self.assertEqual(result["url"], self.base + "/redirect")

    def test_http_error_retains_content(self):
        result = self.fetch("/missing")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 404)
        self.assertEqual(result["error"]["code"], "HTTP_ERROR")
        self.assertIn("Fixture missing", result["items"][0])

    def test_custom_headers_are_sent(self):
        result = self.fetch("/headers", format="json", headers={"X-Fixture": "sent"})
        self.assertEqual(result["data"], {"custom": "sent"})

    def test_timeout_is_bounded(self):
        started = time.monotonic()
        result = self.fetch("/slow", timeoutMs=1000)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "TIMEOUT")
        self.assertLess(time.monotonic() - started, 4)

    def test_invalid_input_never_fetches(self):
        cases = [{"url": "file:///etc/passwd"}, {"url": "javascript:alert(1)"}, {"url": "https://user:password@example.com"}, {"url": "http://example.com:invalid"}, {"url": "https://exa mple.com"}, {"css": "p", "xpath": "//p"}, {"format": "bad"}, {"maxChars": 99}, {"maxItems": 0}, {"timeoutMs": True}, {"waitMs": 30001}, {"headers": {"X-Test": "bad\r\nvalue"}}, {"headers": []}, {"page_action": "alert(1)"}, {"format": "json", "css": "p"}, {"waitMs": 10}, {"waitSelector": "#js"}, {"networkIdle": True}]
        for case in cases:
            with self.subTest(case=case), patch.object(worker, "fetch_response") as fetch:
                result = worker.dispatch({"url": self.base, **case})
                self.assertFalse(result["ok"])
                self.assertIn(result["error"]["code"], ("INVALID_INPUT", "INVALID_URL"))
                fetch.assert_not_called()
        self.assertFalse(worker.dispatch([])["ok"])

    def test_bad_selector_is_structured(self):
        for selector in ({"css": "p["}, {"xpath": "//*["}, {"xpath": "string(//a/@href)", "attribute": "href"}):
            self.assertEqual(self.fetch(**selector)["error"]["code"], "INVALID_SELECTOR")

    def test_error_does_not_echo_credentials(self):
        secret = "credential-should-not-return"
        with patch.object(worker, "fetch_response", side_effect=RuntimeError("proxy http://user:" + secret + "@localhost authorization:" + secret)):
            result = self.fetch(proxy="http://user:" + secret + "@localhost", headers={"Authorization": secret})
        self.assertNotIn(secret, worker.compact(result))
        self.assertEqual(result["error"]["code"], "FETCH_FAILED")

    def test_fetcher_api_mapping(self):
        from scrapling.fetchers import Fetcher, StealthyFetcher
        options = worker.validate({"url": self.base, "mode": "browser", "timeoutMs": 2500, "waitMs": 60, "headers": {"X-Fixture": "x"}, "proxy": "http://localhost:1234", "verifyTls": False, "waitSelector": "#js", "networkIdle": True})
        with patch.object(Fetcher, "get") as fetch:
            worker.fetch_response({**options, "mode": "http", "waitMs": 0, "waitSelector": None, "networkIdle": False})
            self.assertAlmostEqual(fetch.call_args.kwargs["timeout"], 2.5 / 3)
            self.assertEqual(fetch.call_args.kwargs["retries"], 3)
            self.assertEqual(fetch.call_args.kwargs["retry_delay"], 1)
            self.assertFalse(fetch.call_args.kwargs["verify"])
        for mode in ("browser", "stealth"):
            with self.subTest(mode=mode), patch.object(StealthyFetcher, "fetch") as fetch:
                worker.fetch_response({**options, "mode": mode})
                kwargs = fetch.call_args.kwargs
                self.assertEqual(kwargs["timeout"], 2500)
                self.assertEqual(kwargs["wait"], 60)
                self.assertEqual(kwargs["wait_selector"], "#js")
                self.assertEqual(kwargs["extra_headers"], {"X-Fixture": "x"})
                self.assertEqual(kwargs["proxy"], options["proxy"])
                self.assertEqual(kwargs["additional_args"], {"ignore_https_errors": True})
                self.assertNotIn("page_action", kwargs)
                self.assertFalse(kwargs["solve_cloudflare"])
                self.assertNotIn("retries", kwargs)

    def test_health(self):
        with patch.object(worker, "find_chromium_executable", return_value=None):
            result = worker.dispatch({"op": "health"})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["scraplingVersion"], "0.5.4")
        self.assertIsInstance(result["browserAvailable"], bool)
        self.assertFalse(result["browserLaunchTested"])
        self.assertIn("browserHint", result)
        self.assertTrue(result["pythonVersion"].startswith("3."))

    def test_browser_cache_lookup_uses_patchright_revision_without_launching(self):
        from importlib.resources import files
        manifest = json.loads(files("patchright").joinpath("driver", "package", "browsers.json").read_text(encoding="utf-8"))
        revision = next(item["revision"] for item in manifest["browsers"] if item.get("name") == "chromium")
        cache = Path(__file__).resolve().parent / ".test-browser-cache"
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": str(cache)}), patch.object(worker.Path, "is_file", return_value=True):
            executable = worker.find_chromium_executable()
        self.assertEqual(executable, cache / f"chromium-{revision}" / "chrome-win" / "chrome.exe")

    def test_health_reports_cached_browser_without_claiming_launch(self):
        executable = Path(__file__).resolve().parent / ".test-browser-cache" / "chromium-1248" / "chrome-win" / "chrome.exe"
        with patch.object(worker, "find_chromium_executable", return_value=executable):
            result = worker.dispatch({"op": "health"})
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["browserAvailable"])
        self.assertEqual(result["browserExecutable"], str(executable))
        self.assertFalse(result["browserLaunchTested"])

    def test_cli_is_single_utf8_json_and_invalid_input_is_json(self):
        script = str(Path(worker.__file__).resolve())
        for raw in (worker.compact({"url": self.base + "/html", "css": "p.row"}), "not-json", "{} {}"):
            with self.subTest(raw=raw):
                process = subprocess.run([sys.executable, "-B", script], input=raw, text=True, encoding="utf-8", capture_output=True, timeout=15)
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                self.assertEqual(len(process.stdout.splitlines()), 1)
                if raw.startswith('{"url"'):
                    self.assert_ok(result)
                    self.assertIn("Beta 中文", result["items"])
                else:
                    self.assertEqual(result["error"]["code"], "INVALID_INPUT")

    @unittest.skipUnless(os.environ.get("SCRAPLING_TEST_BROWSERS") == "1", "设置 SCRAPLING_TEST_BROWSERS=1 才运行真实浏览器集成测试")
    def test_real_browser_and_stealth_execute_javascript(self):
        for mode in ("browser", "stealth"):
            with self.subTest(mode=mode):
                result = self.fetch(mode=mode, css="#js", waitMs=150, timeoutMs=10000)
                self.assert_ok(result)
                self.assertEqual(result["items"], ["after JS"])


if __name__ == "__main__":
    unittest.main()
