"""抖音图片流程的离线回归；不访问公开网络或伪装线上成功。"""
import contextlib
import importlib.util
import io
import os
import socket
import shutil
import stat
import json
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import douyin_images as images

TARGET = "1234567890123456789"
URL = f"https://www.douyin.com/video/{TARGET}"
PIC = "https://p3.douyinpic.com/fixture.jpg"


@contextlib.contextmanager
def repository_temporary_directory():
    """在隔离副本中继承父目录权限，并只清理由本测试创建的夹具目录。"""
    directory = Path(__file__).resolve().parent / (".test-runtime-" + uuid.uuid4().hex)
    directory.mkdir()
    try:
        yield str(directory)
    finally:
        shutil.rmtree(directory)


def page(image_url=PIC, image_post=True):
    node = {"aweme_id": TARGET, "desc": "目标作品说明"}
    if image_post:
        node["images"] = [{"url_list": [image_url]}]
    else:
        node["video"] = {"origin_cover": {"url_list": [image_url]}}
    script = '<script type="application/json">' + json.dumps({"aweme_detail": node}, ensure_ascii=False) + "</script>"
    return f'<title>目标作品说明 - 抖音</title><link rel="canonical" href="{URL}">' + script


class ImageIdentityTests(unittest.TestCase):
    def test_target_gallery_and_video_cover_are_bound_to_id(self):
        for body in (page(), page(image_post=False)):
            result = images.identify_images(body, URL, URL, 200)
            self.assertEqual(result["state"], "content")
            self.assertEqual(result["id"], TARGET)
            self.assertEqual(result["images"][0]["url"], PIC)

    def test_recommendation_or_arbitrary_dom_img_is_not_a_target_image(self):
        body = f'<title>抖音</title><img src="{PIC}"><img src="https://p1.douyinpic.com/recommend.jpg">'
        result = images.identify_images(body, URL, URL, 200)
        self.assertEqual(result["state"], "images_missing")
        self.assertEqual(result["images"], [])

    def test_unmatched_work_and_obstacle_states_reject_images(self):
        for body, status, final, expected in (
            (page().replace(TARGET, "999"), 200, URL, "target_mismatch"),
            (page(), 403, URL, "access_denied"),
            (page(), 401, URL, "login_required"),
            (page(), 302, URL, "unavailable"),
            ('<title>安全验证</title>' + page(), 200, "https://www.douyin.com/verify/", "challenge"),
            (page() + '<main>请完成安全验证</main>', 200, URL, "challenge"),
            (page() + '<main>当前内容无法展示</main>', 200, URL, "unavailable"),
            (page(), 200, "https://www.douyin.com/video/999", "target_mismatch"),
        ):
            with self.subTest(expected=expected):
                result = images.identify_images(body, URL, final, status)
                self.assertEqual(result["state"], expected)
                self.assertEqual(result["images"], [])

    def test_explicit_access_or_login_page_beats_cached_state(self):
        for marker, expected in (
            ("<title>登录 - 抖音</title>", "login_required"),
            ("<main>请先登录后查看该作品</main>", "login_required"),
            ('<form><input type="PASSWORD"></form>', "login_required"),
            ("<title>访问被拒绝</title>", "access_denied"),
            ("<title>Access Denied</title>", "access_denied"),
        ):
            with self.subTest(marker=marker):
                result = images.identify_images(marker + page(), URL, URL, 200)
                self.assertEqual((result["state"], result["images"]), (expected, []))
        self.assertEqual(images.identify_images('<button>登录</button>' + page(), URL, URL, 200)["state"], "content")

    def test_router_data_ignores_same_id_in_unrelated_branches(self):
        def render(payload):
            return '<script>window._ROUTER_DATA = ' + json.dumps(payload) + ';</script>'

        target = {"awemeId": TARGET, "images": [{"urlList": [PIC]}]}
        for key in ("recommendList", "related_aweme", "comments", "author", "avatar", "feedData", "suggestion",
                    "awemeRecommendList", "video_related", "videoFeed", "userComments", "userAvatar"):
            with self.subTest(key=key):
                self.assertEqual(images.identify_images(render({key: [target]}), URL, URL, 200)["state"], "images_missing")
        other = {"aweme_id": "999", "nested": target}
        self.assertEqual(images.identify_images(render(other), URL, URL, 200)["images"], [])
        payload = {"loaderData": {"video_(id)/page": {"videoInfoRes": {"item_list": [target]}}}}
        self.assertEqual(images.identify_images(render(payload), URL, URL, 200)["images"][0]["url"], PIC)

    def test_nested_post_and_video_cannot_override_outer_work(self):
        for payload in (
            {"image_post_info": {"aweme_id": "999", "images": [{"url_list": [PIC]}]}},
            {"video": {"awemeId": "999", "originCover": {"urlList": [PIC]}}},
            {"imagePostInfo": {"awemeId": TARGET, "aweme_id": None, "images": [PIC]}},
        ):
            body = '<script type="application/json">' + json.dumps({"aweme_id": TARGET, **payload}) + '</script>'
            with self.subTest(payload=payload):
                result = images.identify_images(body, URL, URL, 200)
                self.assertEqual((result["state"], result["images"]), ("images_missing", []))

    def test_nested_image_ids_and_original_fields_are_checked_individually(self):
        other = {"aweme_id": "999", "url_list": [PIC + "?other"]}
        raw = PIC + "?raw"
        entries = [other, {"originImage": other, "url_list": [PIC]}, {"displayImage": other},
                   {"downloadUrl": {"awemeId": TARGET, "urlList": [raw]}, "urlList": [PIC]}]
        body = '<script type="application/json">' + json.dumps({"aweme_id": TARGET, "images": entries}) + '</script>'
        result = images.identify_images(body, URL, URL, 200)
        self.assertEqual([entry["url"] for entry in result["images"]], ["", PIC, "", raw])
        self.assertEqual(result["images"][0]["error"]["code"], "IMAGE_TARGET_MISMATCH")
        self.assertEqual(result["images"][1]["urlSource"], "page_image")
        self.assertEqual(result["images"][3]["urlSource"], "original")
        self.assertNotIn("?other", json.dumps(result))

    def test_marker_and_query_aliases_do_not_override_identity(self):
        for marker in ('<meta name="Og:Url" content="/note/999">', '<link rel="CANONICAL" href="/video/999">'):
            with self.subTest(marker=marker):
                self.assertEqual(images.identify_images(page() + marker, URL, URL, 200)["state"], "target_mismatch")
        for key in ("modalId", "awemeId", "ITEM_ID", "video%49d", "noteId"):
            with self.subTest(key=key):
                agreeing = URL + f"?{key}={TARGET}"
                self.assertEqual(images.identify_images(page(), URL, agreeing, 200)["state"], "content")
                self.assertEqual(images.identify_images(page(), URL, agreeing + f"&{key}=999", 200)["state"], "target_mismatch")

    def test_short_link_must_resolve_to_an_exact_approved_work_route(self):
        short = "https://v.douyin.com/fixture-123/"
        result = images.identify_images(page(), short, URL, 200)
        self.assertEqual(result["id"], TARGET)
        self.assertEqual(result["state"], "content")
        for final in (short, URL + "x", URL + "/comments", "http" + URL[5:],
                      URL.replace("www.", "foo."), URL.replace("www.", "user@www."),
                      f"https://www.douyin.com/?modal_id={TARGET}", URL + "?modal_id=999"):
            with self.subTest(final=final):
                self.assertEqual(images.identify_images(page(), short, final, 200)["state"], "target_mismatch")
        self.assertEqual(images.identify_images(page(), short + "?modal_id=" + TARGET, URL, 200)["state"], "target_mismatch")

    def test_work_url_validation_rejects_spoofs_before_fetch(self):
        from worker import dispatch, validate
        with repository_temporary_directory() as tmp:
            request = {"op": "douyin_images", "url": URL, "outputDirectory": tmp}
            for url in (URL, f"https://www.iesdouyin.com/share/note/{TARGET}/?source=copy", "https://v.douyin.com/valid-short/"):
                self.assertTrue(validate({**request, "url": url})["verifyTls"])
            for url in (URL + "x", URL + "#", URL + "?modal_id=999", "https://v.douyin.com/valid-short/?modal%5Fid=999",
                        "https://www.douyin.com/user/123", f"https://www.douyin.com/?modal_id={TARGET}",
                        f"https://www.douyin.com/aweme/v1/?aweme_id={TARGET}"):
                with self.subTest(url=url), patch("worker.fetch_response") as fetch:
                    response = dispatch({**request, "url": url})
                    self.assertEqual(response["error"]["code"], "INVALID_URL")
                    fetch.assert_not_called()
            for field in ({"headers": {"Authorization": "夹具"}}, {"verifyTls": False}, {"mode": "http", "waitMs": 1}, {"maxImages": 31}):
                with self.subTest(field=field):
                    self.assertEqual(dispatch({**request, **field})["error"]["code"], "INVALID_INPUT")

    def test_conflicting_page_markers_or_state_ids_fail_closed(self):
        with_conflict = page() + '<meta property="og:url" content="/video/999">'
        self.assertEqual(images.identify_images(with_conflict, URL, URL, 200)["state"], "target_mismatch")
        contradictory_state = page().replace('"aweme_id": ', '"awemeId": "999", "aweme_id": ')
        self.assertEqual(images.identify_images(contradictory_state, URL, URL, 200)["state"], "images_missing")

    def test_matching_caption_and_og_image_do_not_attribute_cover(self):
        body = f'<title>目标说明 - 抖音</title><h1>目标说明</h1><link rel="canonical" href="{URL}"><meta property="og:image" content="{PIC}">'
        result = images.identify_images(body, URL, URL, 200)
        self.assertEqual(result["state"], "images_missing")
        self.assertEqual(result["images"], [])

    def test_prefers_target_gallery_and_original_fields_over_cover_and_preview(self):
        raw = PIC + "?source=original"
        state = [
            {"awemeId": TARGET, "desc": "旧说明", "video": {"originCover": {"urlList": [PIC + "?source=cover"]}}},
            {"aweme_id": TARGET, "images": [{"url_list": ["https://example.org/denied.jpg"]}]},
            {"aweme_id": "999", "images": [{"url_list": [PIC + "?source=other"]}]},
            {"aweme_id": TARGET, "desc": "图集说明", "images": [], "imagePostInfo": {"images": [
                {"url_list": [PIC], "originImage": {"urlList": [raw]}},
                {"displayImage": {"urlList": [PIC]}},
            ]}},
        ]
        body = '<script type="application/json">' + json.dumps(state) + '</script>'
        result = images.identify_images(body, URL, URL, 200)
        self.assertEqual(result["caption"], "图集说明")
        self.assertEqual([(item["kind"], item["url"], item["urlSource"]) for item in result["images"]],
                         [("gallery", raw, "original"), ("gallery", PIC, "page_image")])

    def test_rejected_host_stays_visible_as_failed_original_slot(self):
        result = images.identify_images(page("https://evil.example/p.jpg"), URL, URL, 200)
        self.assertEqual(result["state"], "content")
        self.assertEqual(result["images"][0]["url"], "")
        self.assertEqual(result["images"][0]["error"]["code"], "IMAGE_URL_REJECTED")

    def test_url_filter_blocks_plain_http_credentials_ports_and_suffix_tricks(self):
        for url in (
            "http://p3.douyinpic.com/a.jpg", "https://user@p3.douyinpic.com/a.jpg",
            "https://p3.douyinpic.com:444/a.jpg", "https://douyinpic.com.evil.example/a.jpg",
            "https://127.0.0.1/a.jpg", "https://p3.douyinpic.com/a.jpg#frag",
        ):
            with self.subTest(url=url):
                self.assertEqual(images.image_url(url), "")


class DownloadTests(unittest.TestCase):
    class Sock:
        def settimeout(self, _value):
            pass

    class Response:
        status = 200
        def __init__(self, body, headers=None):
            self.body = body
            self.headers = {"Content-Type": "image/webp", "Content-Length": str(len(body)), **(headers or {})}
            self.offset = 0
        def getheader(self, key, default=""):
            return self.headers.get(key, default)
        def read1(self, size):
            value = self.body[self.offset:self.offset + size]
            self.offset += len(value)
            return value

    class Connection:
        def __init__(self, response):
            self.response = response
            self.sock = DownloadTests.Sock()
        def request(self, *_args, **_kwargs):
            pass
        def getresponse(self):
            return self.response
        def close(self):
            pass

    def test_download_accounts_bytes_and_checks_declared_length(self):
        body = b"abc123"
        connection = self.Connection(self.Response(body))
        budget = {"used": 0}
        with patch.object(images, "PublicHTTPSConnection", return_value=connection):
            payload, final_url = images.download_image(PIC, images.time.monotonic() + 5, budget)
        self.assertEqual(payload, body)
        self.assertEqual(final_url, PIC)
        self.assertEqual(budget["used"], len(body))

    def test_rejects_redirect_to_unapproved_host_before_second_request(self):
        class Redirect(self.Response):
            status = 302
            def __init__(self):
                self.headers = {"Location": "https://evil.example/a.jpg"}
        connection = self.Connection(Redirect())
        with patch.object(images, "PublicHTTPSConnection", return_value=connection):
            with self.assertRaises(images.ImageError) as caught:
                images.download_image(PIC, images.time.monotonic() + 5, {"used": 0})
        self.assertEqual(caught.exception.code, "IMAGE_URL_REJECTED")

    def test_budget_exhaustion_is_detected_before_fetch(self):
        with self.assertRaises(images.ImageError) as caught:
            images.download_image(PIC, images.time.monotonic() + 5, {"used": images.MAX_TOTAL_BYTES})
        self.assertEqual(caught.exception.code, "TOTAL_SIZE_LIMIT")


class OutputAndPipelineTests(unittest.TestCase):
    def test_output_root_rejects_relative_parent_and_device_names(self):
        for path in ("relative", "../escape", "CON", "NUL.txt"):
            with self.subTest(path=path):
                with self.assertRaises(images.ImageError):
                    images.output_root(path)

    def test_shared_preview_budget_covers_caption_then_ocr(self):
        value = {"caption": "中" * 8, "images": [{"ocr": {"text": "文" * 8, "lines": [{"text": "hidden"}]}}]}
        result = images.preview_result(value, 10)
        self.assertEqual(len(result["caption"]) + len(result["images"][0]["ocr"]["text"]), 10)
        self.assertTrue(result["truncated"])
        self.assertNotIn("lines", result["images"][0]["ocr"])
        self.assertEqual(len(value["images"][0]["ocr"]["lines"]), 1)

    def test_pipeline_marks_result_completed_when_last_item_exactly_uses_total_budget(self):
        class Response:
            url, status, body = URL, 200, page()
        class FakeImage:
            def close(self):
                pass
        with repository_temporary_directory() as tmp:
            request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "runId": "a" * 32, "maxImages": 1, "maxChars": 500}
            item = {"url": PIC, "kind": "gallery", "source": "douyin-state"}
            with patch.object(images, "identify_images", return_value={"state": "content", "reason": "", "id": TARGET, "caption": "正文", "captionTruncated": False, "source": "douyin-state", "discoveryTruncated": False, "images": [item]}), \
                 patch.object(images, "make_engine", return_value=object()), \
                 patch.object(images, "download_image", side_effect=lambda _url, _deadline, budget: (budget.update(used=images.MAX_TOTAL_BYTES) or b"raw", PIC)), \
                 patch.object(images, "validate_image", return_value=("webp", 100, 100, FakeImage())), \
                 patch.object(images, "ocr_image", return_value={"state": "content", "text": "文字", "lines": [], "truncated": False}):
                result = images.run_pipeline(Response(), request)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["pipelineState"], "completed")
            self.assertFalse(result.get("error"))
            manifest = json.loads(Path(result["manifestPath"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["pipelineState"], "completed")
            self.assertTrue(Path(result["textPath"]).is_file())


class BoundaryTests(unittest.TestCase):
    def test_public_dns_rejects_private_loopback_and_mixed_answers(self):
        for addresses in (["127.0.0.1"], ["10.1.2.3"], ["::1"], ["169.254.169.254"], ["224.0.0.1"], ["ff02::1"], ["8.8.8.8", "192.168.0.1"]):
            answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in addresses]
            with self.subTest(addresses=addresses), patch.object(images.socket, "getaddrinfo", return_value=answers):
                with self.assertRaises(images.ImageError) as caught:
                    images.public_address("p3.douyinpic.com")
                self.assertEqual(caught.exception.code, "IMAGE_ADDRESS_REJECTED")
        with patch.object(images.socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]):
            self.assertEqual(images.public_address("p3.douyinpic.com"), "8.8.8.8")

    def test_redirect_mime_length_size_and_deadline_boundaries(self):
        cases = [
            ({"Content-Type": "text/html"}, b"abc", "IMAGE_TYPE_REJECTED"),
            ({"Content-Length": "999"}, b"abc", "IMAGE_INCOMPLETE"),
            ({"Content-Length": "invalid"}, b"abc", "IMAGE_SIZE_LIMIT"),
            ({"Content-Length": str(images.MAX_IMAGE_BYTES + 1)}, b"abc", "IMAGE_SIZE_LIMIT"),
            ({}, b"", "IMAGE_EMPTY"),
        ]
        for headers, body, code in cases:
            response = DownloadTests.Response(body, headers)
            with self.subTest(code=code), patch.object(images, "PublicHTTPSConnection", return_value=DownloadTests.Connection(response)):
                with self.assertRaises(images.ImageError) as caught:
                    images.download_image(PIC, images.time.monotonic() + 5, {"used": 0})
                self.assertEqual(caught.exception.code, code)
        redirect = DownloadTests.Response(b"", {"Location": PIC})
        redirect.status = 302
        with patch.object(images, "PublicHTTPSConnection", side_effect=lambda *_a, **_k: DownloadTests.Connection(redirect)) as connection:
            with self.assertRaises(images.ImageError) as caught:
                images.download_image(PIC, images.time.monotonic() + 5, {"used": 0})
            self.assertEqual(caught.exception.code, "IMAGE_REDIRECT_LIMIT")
            self.assertEqual(connection.call_count, 4)
        with patch.object(images, "PublicHTTPSConnection") as connection:
            with self.assertRaises(images.ImageError) as caught:
                images.download_image(PIC, images.time.monotonic() - 1, {"used": 0})
            self.assertEqual(caught.exception.code, "TIMEOUT")
            connection.assert_not_called()
        response = DownloadTests.Response(b"abcde", {"Content-Length": ""})
        budget = {"used": images.MAX_TOTAL_BYTES - 2}
        with patch.object(images, "PublicHTTPSConnection", return_value=DownloadTests.Connection(response)):
            with self.assertRaises(images.ImageError) as caught:
                images.download_image(PIC, images.time.monotonic() + 5, budget)
            self.assertEqual(caught.exception.code, "IMAGE_SIZE_LIMIT")
        self.assertGreater(budget["used"], images.MAX_TOTAL_BYTES)

    def test_output_rejects_network_device_file_and_reparse_paths(self):
        for path in ("//server/share/out", "\\\\server\\share\\out", "\\\\?\\C:\\out", "/tmp/../out"):
            with self.subTest(path=path), self.assertRaises(images.ImageError):
                images.output_root(path)
        with repository_temporary_directory() as tmp:
            file = Path(tmp) / "ordinary.txt"
            file.write_text("本地夹具", encoding="utf-8")
            with self.assertRaises(images.ImageError):
                images.output_root(str(file / "child"))
            directory = Path(tmp) / "reparse"
            directory.mkdir()
            original = Path.lstat
            class Reparse:
                st_mode = stat.S_IFDIR
                st_file_attributes = 0x400
            def lstat(path, *args, **kwargs):
                return Reparse() if path == directory else original(path, *args, **kwargs)
            with patch.object(Path, "lstat", lstat), self.assertRaises(images.ImageError):
                images.output_root(str(directory))

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "当前 Python 未安装可选 Pillow")
    def test_real_pillow_decoder_validates_bytes_and_dimensions(self):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new("RGB", (80, 30), "white").save(buffer, "PNG")
        original_limit = Image.MAX_IMAGE_PIXELS
        extension, width, height, rgb = images.validate_image(buffer.getvalue())
        self.assertEqual(Image.MAX_IMAGE_PIXELS, original_limit)
        self.assertEqual((extension, width, height), ("png", 80, 30))
        rgb.close()
        for body in (b"<html>not an image</html>", b"RIFFbroken"):
            with self.assertRaises(images.ImageError):
                images.validate_image(body)
        with patch.object(images, "MAX_PIXELS", 100), self.assertRaises(images.ImageError):
            images.validate_image(buffer.getvalue())
        self.assertEqual(Image.MAX_IMAGE_PIXELS, original_limit)
        # 先前的超限图不能影响下一张正常图，也不能放宽宿主原有的限制。
        with images.validate_image(buffer.getvalue())[3] as decoded:
            self.assertEqual(decoded.size, (80, 30))
        with patch.object(Image, "MAX_IMAGE_PIXELS", 2000):
            with self.assertRaises(images.ImageError) as caught:
                images.validate_image(buffer.getvalue())
            self.assertEqual(caught.exception.code, "INVALID_IMAGE")
            self.assertEqual(Image.MAX_IMAGE_PIXELS, 2000)


class PipelineRecoveryTests(unittest.TestCase):
    class Response:
        url, status, body = URL, 200, page()
    class FakeImage:
        width, height = 100, 100
        def close(self):
            pass

    def test_partial_failure_preserves_original_bytes_hash_full_text_and_order(self):
        entries = [{"url": PIC, "kind": "gallery", "source": "douyin-state"}, {"url": PIC + "?second", "kind": "gallery", "source": "douyin-state"}]
        identified = {"state": "content", "reason": "", "id": TARGET, "caption": "作品", "source": "douyin-state", "images": entries}
        with repository_temporary_directory() as tmp:
            request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "runId": "b" * 32, "maxImages": 2, "maxChars": 100}
            raw = b"original image bytes"
            with patch.object(images, "identify_images", return_value=identified), patch.object(images, "make_engine", return_value=object()), patch.object(images, "download_image", side_effect=[(raw, PIC), images.ImageError("IMAGE_HTTP_ERROR", "夹具拒绝")]), patch.object(images, "validate_image", return_value=("png", 100, 100, self.FakeImage())), patch.object(images, "ocr_image", return_value={"state": "content", "text": "识别文字" * 200, "lines": [{"text": "完整行"}], "truncated": False}):
                result = images.run_pipeline(self.Response(), request)
            self.assertFalse(result["ok"])
            self.assertEqual(result["pipelineState"], "partial")
            self.assertEqual(result["downloadedCount"], 1)
            self.assertEqual([item["state"] for item in result["images"]], ["completed", "failed"])
            self.assertTrue(result["truncated"])
            manifest = json.loads(Path(result["manifestPath"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["images"][0]["ocr"]["text"], "识别文字" * 200)
            self.assertEqual(Path(manifest["images"][0]["filePath"]).read_bytes(), raw)
            self.assertEqual(manifest["images"][0]["sha256"], images.hashlib.sha256(raw).hexdigest())
            self.assertFalse(list(Path(result["outputDirectory"]).glob("*.tmp")))
            with patch.object(images, "identify_images", return_value={**identified, "images": entries}), self.assertRaises(images.ImageError) as caught:
                images.run_pipeline(self.Response(), request)
            self.assertEqual(caught.exception.code, "OUTPUT_EXISTS")

    def test_preview_and_model_truncation_have_distinct_completion_states(self):
        for state, text, cut, completed, text_count in (
            ("content", "示例文字" * 90, False, True, 1),
            ("content", "模型结果", True, False, 1),
            ("no_text", "", False, True, 0),
        ):
            with self.subTest(state=state, cut=cut), repository_temporary_directory() as tmp:
                request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "maxImages": 1, "maxChars": 100}
                output = {"state": state, "text": text, "lines": [], "truncated": cut}
                with (patch.object(images, "make_engine", return_value=object()),
                      patch.object(images, "download_image", return_value=(b"raw", PIC)),
                      patch.object(images, "validate_image", return_value=("png", 100, 100, self.FakeImage())),
                      patch.object(images, "ocr_image", return_value=output)):
                    result = images.run_pipeline(self.Response(), request)
                manifest = json.loads(Path(result["manifestPath"]).read_text(encoding="utf-8"))
                self.assertEqual(result["ok"], completed)
                self.assertEqual(result["pipelineState"], "completed" if completed else "partial")
                self.assertEqual((result["downloadedCount"], result["ocrCount"], result["textImageCount"]), (1, int(completed), text_count))
                self.assertEqual(manifest["truncated"], cut)
                self.assertEqual(manifest["images"][0]["ocr"]["text"], text)
                self.assertEqual(result["images"][0]["ocr"]["textTruncated"], len(text) > 100)
                self.assertEqual(result["truncated"], cut or len(text) > 100)
                if cut:
                    self.assertEqual(manifest["images"][0]["error"]["code"], "OCR_TRUNCATED")
                    self.assertEqual(manifest["images"][0]["state"], "partial")

    def test_invalid_image_does_not_create_an_original_or_run_ocr(self):
        with repository_temporary_directory() as tmp:
            request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "maxImages": 1, "maxChars": 500}
            with (patch.object(images, "make_engine", return_value=object()),
                  patch.object(images, "download_image", return_value=(b"bad", PIC)),
                  patch.object(images, "validate_image", side_effect=images.ImageError("INVALID_IMAGE", "无效图像夹具")),
                  patch.object(images, "ocr_image") as ocr):
                result = images.run_pipeline(self.Response(), request)
            ocr.assert_not_called()
            self.assertFalse(result["ok"])
            self.assertEqual(result["pipelineState"], "failed")
            self.assertEqual(result["images"][0]["error"]["code"], "INVALID_IMAGE")
            self.assertEqual((result["downloadedCount"], result["ocrCount"], result["textImageCount"]), (0, 0, 0))
            self.assertEqual(sorted(p.name for p in Path(result["outputDirectory"]).iterdir()), ["manifest.json", "text.txt"])

    def test_missing_ocr_and_timeout_save_honest_final_manifest(self):
        for error in (ImportError("夹具依赖缺失"), images.ImageError("TIMEOUT", "夹具时限")):
            with self.subTest(error=type(error).__name__), repository_temporary_directory() as tmp:
                request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "maxImages": 1, "maxChars": 500}
                with patch.object(images, "make_engine", side_effect=error), patch.object(images, "download_image") as download:
                    result = images.run_pipeline(self.Response(), request)
                self.assertFalse(result["ok"])
                self.assertEqual(result["pipelineState"], "failed")
                self.assertEqual(result["images"][0]["state"], "skipped")
                download.assert_not_called()
                manifest = json.loads(Path(result["manifestPath"]).read_text(encoding="utf-8"))
                self.assertEqual(manifest["pipelineState"], "failed")
                self.assertIn(manifest["error"]["code"], ("OCR_DEPENDENCY_MISSING", "TIMEOUT"))

    def test_interruption_leaves_parseable_running_progress(self):
        with repository_temporary_directory() as tmp:
            request = {"_deadline": images.time.monotonic() + 30, "url": URL, "outputDirectory": tmp, "runId": "c" * 32, "maxImages": 1, "maxChars": 500}
            with patch.object(images, "make_engine", return_value=object()), patch.object(images, "download_image", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                images.run_pipeline(self.Response(), request)
            manifest = json.loads((Path(tmp) / ("douyin-" + "c" * 32) / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(manifest["ok"])
            self.assertEqual(manifest["pipelineState"], "running")
            self.assertEqual(manifest["images"][0]["state"], "downloading")


@unittest.skipUnless(os.environ.get("SCRAPLING_TEST_OCR") == "1", "启用 SCRAPLING_TEST_OCR=1 才运行真实本地模型")
class RealOCRTests(unittest.TestCase):
    def test_bilingual_fixture_saves_verified_image_and_text(self):
        from PIL import Image, ImageDraw, ImageFont

        font_path = os.environ.get("SCRAPLING_TEST_OCR_FONT")
        if not font_path and os.environ.get("WINDIR"):
            font_path = str(Path(os.environ["WINDIR"]) / "Fonts" / "msyh.ttc")
        self.assertTrue(font_path and Path(font_path).is_file(), "请配置 SCRAPLING_TEST_OCR_FONT 为支持中文的字体文件")
        font = ImageFont.truetype(font_path, 74)
        buffer = io.BytesIO()
        with Image.new("RGB", (920, 270), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.text((60, 24), "本地文字识别", font=font, fill="black")
            draw.text((60, 140), "LOCAL OCR 123", font=font, fill="black")
            image.save(buffer, "PNG")
        raw = buffer.getvalue()
        destination = os.environ.get("SCRAPLING_TEST_OCR_OUTPUT")
        context = contextlib.nullcontext(destination) if destination else repository_temporary_directory()
        with context as tmp:
            request = {"_deadline": images.time.monotonic() + 90, "url": URL, "outputDirectory": str(Path(tmp).resolve()), "maxImages": 1, "maxChars": 2000}

            def download(url, _deadline, budget):
                self.assertEqual(url, PIC)
                budget["used"] += len(raw)
                return raw, PIC

            # 仅替换网络响应；归属判断、解码、模型推理和落盘均执行真实代码。
            with patch.object(images, "download_image", side_effect=download):
                result = images.run_pipeline(PipelineRecoveryTests.Response(), request)
            self.assertTrue(result["ok"], result)
            manifest = json.loads(Path(result["manifestPath"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["pipelineState"], "completed")
            item = manifest["images"][0]
            self.assertEqual(Path(item["filePath"]).read_bytes(), raw)
            self.assertEqual(item["sha256"], images.hashlib.sha256(raw).hexdigest())
            self.assertTrue(all(0 <= line["confidence"] <= 1 and len(line["box"]) == 4 for line in item["ocr"]["lines"]))
            self.assertIn("本地文字识别", "".join(item["ocr"]["text"].split()))
            self.assertIn("LOCALOCR123", "".join(item["ocr"]["text"].upper().split()))
            self.assertIn(item["ocr"]["text"], Path(result["textPath"]).read_text(encoding="utf-8"))
            if destination:
                print(f"真实本地 OCR 夹具清单：{result['manifestPath']}")


if __name__ == "__main__":
    unittest.main()
