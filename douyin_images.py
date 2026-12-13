"""仅从抖音已返回的目标作品页面识别图片，下载后在本地完成 OCR。"""
from __future__ import annotations

import copy
import hashlib
import importlib.metadata
import ipaddress
import json
import math
import os
import socket
import ssl
import stat
import time
import warnings
from datetime import datetime, timezone
from http.client import HTTPSConnection
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from bs4 import BeautifulSoup

from platform_extract import clean, documents, objects, page_obstacle, parse_douyin_work_url

# 图片必须来自已匹配的作品对象；不接收任意下载地址，不调用作品详情接口。
IMAGE_DOMAINS = ("douyinpic.com", "byteimg.com", "ibytedtos.com", "pstatp.com", "toutiaoimg.com", "douyincdn.com")
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_PIXELS = 24_000_000
MAX_TEXT_PER_IMAGE = 20000
MAX_LINES_PER_IMAGE = 500


class ImageError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def image_url(value):
    if not isinstance(value, str) or len(value) > 4096 or any(c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in value):
        return ""
    if value.startswith("//"):
        value = "https:" + value
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or parsed.username is not None or parsed.password is not None or parsed.port not in (None, 443) or parsed.fragment:
            return ""
        if not any(host == domain or host.endswith("." + domain) for domain in IMAGE_DOMAINS):
            return ""
        return value
    except ValueError:
        return ""


def _urls(value, keys=("url_list", "urlList", "url")):
    if isinstance(value, str):
        return [value]
    if not isinstance(value, dict):
        return []
    result = []
    for key in keys:
        field = value.get(key)
        if isinstance(field, list):
            result.extend(item for item in field[:8] if isinstance(item, str))
        elif isinstance(field, str):
            result.append(field)
    return result


def _allowlisted(candidates):
    return next((url for candidate in candidates if (url := image_url(candidate))), "")


def _work_ids(node):
    values = [node[key] for key in ("aweme_id", "awemeId") if key in node]
    return {str(value) if type(value) in (str, int) else "" for value in values}


def _belongs_to_work(value, wanted):
    # 子对象通常不带作品 ID，此时继承父级归属。若显式给出，必须全部相符。
    return not isinstance(value, dict) or _work_ids(value).issubset({wanted})


def _entry(value, kind, wanted, *, original=False):
    if not _belongs_to_work(value, wanted):
        return {"url": "", "kind": kind, "source": "douyin-state", "urlSource": "unavailable",
                "error": {"code": "IMAGE_TARGET_MISMATCH", "message": "图项中的作品标识与目标不符，已跳过。"}}
    preferred, display = [], []
    if isinstance(value, dict):
        for key in ("origin_image", "originImage", "original_image", "originalImage", "download_url", "downloadUrl"):
            field = value.get(key)
            if _belongs_to_work(field, wanted):
                preferred.extend(_urls(field))
        preferred.extend(_urls(value, ("download_url_list", "downloadUrlList", "download_url", "downloadUrl")))
        for key in ("display_image", "displayImage"):
            field = value.get(key)
            if _belongs_to_work(field, wanted):
                display.extend(_urls(field))
    direct = _urls(value)
    if original:
        preferred.extend(direct)
    raw = _allowlisted(preferred)
    selected = raw or _allowlisted(direct + display)
    entry = {"url": selected, "kind": kind, "source": "douyin-state", "urlSource": "original" if raw else "page_image"}
    if not selected:
        entry["urlSource"] = "unavailable"
        entry["error"] = {"code": "IMAGE_URL_REJECTED", "message": "该目标图项没有受支持的公开 HTTPS 图片地址；未保存被拒绝的地址。"}
    return entry


def _page_markers_match(soup, final_url, wanted):
    for node in soup.select('link[rel~="canonical" i][href], meta[property="og:url" i][content], meta[name="og:url" i][content]'):
        marker = node.get("href") if node.name == "link" else node.get("content")
        try:
            if marker and parse_douyin_work_url(urljoin(final_url, marker)) == wanted:
                continue
        except ValueError:
            pass
        return False
    return True


def _skip_unrelated_branch(node, key):
    # 推荐列表可能带场景前缀。拒绝这些子树，即使其中带有当前 ID。
    branch = key.casefold().replace("_", "").replace("-", "")
    unrelated = ("recommend", "related", "suggest", "feed", "author", "avatar", "comment", "hotlist", "similar")
    return bool(_work_ids(node)) or any(label in branch for label in unrelated)


def identify_images(html, requested_url, final_url, status):
    """按作品 ID 绑定图片；验证、拒绝和目标不符优先于缓存中的内容。"""
    def reject(state, reason, identity=""):
        return {"state": state, "reason": reason, "id": identity, "images": []}

    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("style, noscript, template"):
        node.decompose()
    # 可见的障碍标记优先于脚本中残留的作品说明和图片。
    state, reason = page_obstacle("douyin", soup, final_url, status, soup.get_text("\n", strip=True)[:2000])
    if state:
        return reject(state, reason)
    if status != 200:
        return reject("unavailable", "本次响应没有返回完整的 HTTP 200 作品页面。")
    requested_id = parse_douyin_work_url(requested_url, allow_short=True)
    wanted = parse_douyin_work_url(final_url)
    if requested_id is None or not wanted or (requested_id and requested_id != wanted):
        return reject("target_mismatch", "最终页面不是与请求匹配的受支持 HTTPS 作品路由。")
    if not _page_markers_match(soup, final_url, wanted):
        return reject("target_mismatch", "页面声明的作品标识与最终作品路由不一致。")

    best_gallery, best_cover, largest_gallery = None, None, 0
    caption = ""
    for node in objects(documents(soup), skip_branch=_skip_unrelated_branch):
        if _work_ids(node) != {wanted}:
            continue
        description = clean(node.get("desc"))
        caption = caption or description
        posts = [node.get(key) for key in ("image_post_info", "imagePostInfo")]
        galleries = [node.get("images"), *(post.get("images") for post in posts
                                           if isinstance(post, dict) and _belongs_to_work(post, wanted))]
        for gallery in galleries:
            if not isinstance(gallery, list) or not gallery:
                continue
            largest_gallery = max(largest_gallery, len(gallery))
            entries = [_entry(value, "gallery", wanted) for value in gallery[:200]]
            valid = sum(bool(entry["url"]) for entry in entries)
            explicit = sum(entry["urlSource"] == "original" for entry in entries)
            rank = (valid, explicit, len(gallery))
            if best_gallery is None or rank > best_gallery[0]:
                best_gallery = (rank, entries, description)
        video = node.get("video")
        if isinstance(video, dict) and _belongs_to_work(video, wanted):
            for key in ("origin_cover", "originCover", "cover"):
                if not video.get(key):
                    continue
                entry = _entry(video[key], "cover", wanted, original=key != "cover")
                rank = (bool(entry["url"]), entry["urlSource"] == "original")
                if best_cover is None or rank > best_cover[0]:
                    best_cover = (rank, [entry], description)
    chosen = best_gallery or best_cover
    if chosen is None:
        return reject("images_missing", "页面没有明确归属于该作品的图集或封面；未使用通用元数据、头像或推荐图。", wanted)

    # 保留被拒绝项；去重仅针对已经存在的完全相同 URL。
    unique, seen = [], set()
    for entry in chosen[1]:
        if not entry["url"] or entry["url"] not in seen:
            unique.append(entry)
            seen.add(entry["url"])
    caption = chosen[2] or caption
    return {"state": "content", "reason": "", "id": wanted, "caption": caption[:20000], "captionTruncated": len(caption) > 20000, "source": "douyin-state", "discoveryTruncated": largest_gallery > len(chosen[1]) and best_gallery is not None, "images": unique}


def remaining(deadline):
    value = deadline - time.monotonic()
    if value <= 0:
        raise ImageError("TIMEOUT", "图片与文字提取超过总时限。")
    return value


def public_address(host):
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(item[4][0] for item in addresses))
        parsed_ips = [ipaddress.ip_address(ip) for ip in ips]
        if not parsed_ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in parsed_ips):
            raise ValueError()
        return ips[0]
    except (OSError, ValueError):
        raise ImageError("IMAGE_ADDRESS_REJECTED", "图片域名未解析为公开网络地址。") from None


class PublicHTTPSConnection(HTTPSConnection):
    def connect(self):
        # 固定公有解析结果，TLS 按原域名校验证书，避免检查后再次解析。
        address = public_address(self.host)
        self.sock = socket.create_connection((address, 443), self.timeout)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


def download_image(url, deadline, budget):
    current = url
    for hop in range(4):
        if not image_url(current):
            raise ImageError("IMAGE_URL_REJECTED", "图片地址或跳转不属于支持的公开 HTTPS 图片域名。")
        maximum = min(MAX_IMAGE_BYTES, MAX_TOTAL_BYTES - budget["used"])
        if maximum <= 0:
            raise ImageError("TOTAL_SIZE_LIMIT", "本次图片下载总量达到限制。")
        parsed = urlsplit(current)
        connection = PublicHTTPSConnection(parsed.hostname, timeout=min(15, remaining(deadline)), context=ssl.create_default_context())
        try:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={"Accept": "image/*", "User-Agent": "Scrapling-DSH/0.3.0"})
            transfer_socket = connection.sock
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location", "")
                if not location or hop == 3:
                    raise ImageError("IMAGE_REDIRECT_LIMIT", "图片跳转次数超出限制。")
                current = urljoin(current, location)
                continue
            if response.status != 200:
                raise ImageError("IMAGE_HTTP_ERROR", "图片服务器未返回 HTTP 200。")
            mime = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                raise ImageError("IMAGE_TYPE_REJECTED", "响应不是支持的 JPEG、PNG 或 WebP 图片。")
            length = response.getheader("Content-Length")
            if length and (not length.isdigit() or int(length) > maximum):
                raise ImageError("IMAGE_SIZE_LIMIT", "图片超过下载大小限制。")
            body = bytearray()
            while True:
                wait = min(10, remaining(deadline))
                if transfer_socket:
                    transfer_socket.settimeout(wait)
                # read1 逐次计时与记账，避免 read(n) 在慢速分段响应中反复刷新套接字时限。
                chunk = response.read1(min(65536, maximum - len(body) + 1))
                if not chunk:
                    break
                budget["used"] += len(chunk)
                body.extend(chunk)
                if len(body) > maximum:
                    raise ImageError("IMAGE_SIZE_LIMIT", "图片超过下载大小限制。")
                remaining(deadline)
            remaining(deadline)
            if not body:
                raise ImageError("IMAGE_EMPTY", "图片响应为空。")
            if length and len(body) != int(length):
                raise ImageError("IMAGE_INCOMPLETE", "图片响应没有达到声明的字节长度。")
            return bytes(body), current
        except ImageError:
            raise
        except (TimeoutError, socket.timeout):
            raise ImageError("TIMEOUT", "图片下载超过连接或总时限。") from None
        except Exception:
            raise ImageError("IMAGE_DOWNLOAD_FAILED", "图片下载失败；未返回可能包含敏感信息的上游错误。") from None
        finally:
            connection.close()
    raise ImageError("IMAGE_REDIRECT_LIMIT", "图片跳转次数超出限制。")


def _load_decoder():
    try:
        from PIL import Image, ImageOps
    except (ImportError, OSError):
        raise ImageError("OCR_DEPENDENCY_MISSING", "本地图像解码依赖不可用，请安装 requirements-ocr.txt。") from None
    return Image, ImageOps


def validate_image(body):
    Image, ImageOps = _load_decoder()
    # 在解码前逐图检查像素上限，保留调用方和 Pillow 自身的进程级限制。
    formats = ("JPEG", "PNG", "WEBP")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(body), formats=formats) as image:
                if image.width * image.height > MAX_PIXELS or image.width < 16 or image.height < 16:
                    raise ValueError()
                extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image.format]
                width, height = image.size
                image.verify()
            with Image.open(BytesIO(body), formats=formats) as image:
                # OCR 使用应用方向信息后的首帧，落盘图片仍保留原始字节。
                rgb = ImageOps.exif_transpose(image).convert("RGB")
                rgb.thumbnail((2400, 2400))
                return extension, width, height, rgb.copy()
    except Exception:
        raise ImageError("INVALID_IMAGE", "图片字节无效、尺寸超限或格式不受支持。") from None


def output_root(value):
    """输出位置只来自工具参数；拒绝网络、设备、链接及非目录路径。"""
    if not isinstance(value, str) or not value.strip() or len(value) > 1000 or any(ord(c) < 32 for c in value):
        raise ImageError("INVALID_OUTPUT_DIRECTORY", "outputDirectory 必须是长度不超过 1000 的本地绝对目录。")
    path = Path(value)
    normalized = value.replace(chr(92), "/")
    if not path.is_absolute() or normalized.startswith("//") or ".." in path.parts:
        raise ImageError("INVALID_OUTPUT_DIRECTORY", "输出目录必须为本地绝对路径，不允许网络路径、设备路径或上级跳转。")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 6):
            raise ImageError("INVALID_OUTPUT_DIRECTORY", "输出目录必须位于可用的本地磁盘，不能使用网络映射盘。")
    reserved = {"CON", "PRN", "AUX", "NUL", *("COM" + str(n) for n in range(1, 10)), *("LPT" + str(n) for n in range(1, 10))}
    for part in path.parts[1:]:
        if part.split(".", 1)[0].upper() in reserved or (os.name == "nt" and (":" in part or part.endswith((" ", ".")))):
            raise ImageError("INVALID_OUTPUT_DIRECTORY", "输出目录包含保留名称或设备路径。")
    try:
        for parent in reversed((path, *path.parents)):
            try:
                info = parent.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or not stat.S_ISDIR(info.st_mode):
                raise ImageError("INVALID_OUTPUT_DIRECTORY", "输出目录及其父级不能是链接、重解析点或普通文件。")
        return path.absolute()
    except OSError:
        raise ImageError("INVALID_OUTPUT_DIRECTORY", "无法安全检查输出目录。") from None


def make_engine():
    _load_decoder()
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, print_verbose=False)


def ocr_image(engine, image):
    import numpy as np
    # RapidOCR 使用 BGR 数组；模型由本地依赖包提供，不调用云端识别服务。
    result, _elapsed = engine(np.asarray(image)[:, :, ::-1].copy())
    lines, used, truncated = [], 0, False
    for item in result or []:
        if len(lines) >= MAX_LINES_PER_IMAGE:
            truncated = True
            break
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        try:
            text, score = str(item[1]).strip(), float(item[2])
            box = [[round(float(point[0]), 1), round(float(point[1]), 1)] for point in item[0]][:4]
        except (TypeError, ValueError, IndexError, OverflowError):
            continue
        if not text or not math.isfinite(score) or len(box) != 4 or any(not math.isfinite(number) for point in box for number in point):
            continue
        room = MAX_TEXT_PER_IMAGE - used - (1 if lines else 0)
        value = text[:max(0, room)]
        if not value:
            truncated = True
            break
        lines.append({"text": value, "confidence": round(min(1.0, max(0.0, score)), 4), "box": box})
        used += len(value) + (1 if len(lines) > 1 else 0)
        if len(value) < len(text):
            truncated = True
            break
    return {"state": "content" if lines else "no_text", "text": "\n".join(line["text"] for line in lines), "lines": lines, "truncated": truncated, "boxCoordinates": "ocr_image_pixels", "ocrWidth": image.width, "ocrHeight": image.height}


def ocr_health():
    result = {"available": False, "engine": "rapidocr-onnxruntime", "version": None, "initializationTested": False}
    try:
        result["version"] = importlib.metadata.version("rapidocr-onnxruntime")
        from rapidocr_onnxruntime import RapidOCR  # noqa: F401
        _load_decoder()
        result["available"] = True
        result["hint"] = "依赖导入正常；模型初始化和实际识别由图片工具执行。"
    except Exception:
        result["hint"] = "在插件配置的 Python 环境安装 requirements-ocr.txt；不需要云端密钥。"
    return result


def preview_result(result, maximum):
    """仅限制说明与 OCR 文字的共享预览预算；来源、状态和路径单独有界。"""
    preview, available = copy.deepcopy(result), maximum
    caption = preview.get("caption", "")
    preview["caption"] = caption[:available]
    preview["captionTruncated"] = bool(preview.get("captionTruncated") or len(caption) > available)
    preview["truncated"] = bool(preview.get("truncated") or preview["captionTruncated"])
    available -= len(preview["caption"])
    for item in preview.get("images", []):
        if "ocr" not in item:
            continue
        ocr = item["ocr"]
        text = ocr.get("text", "")
        ocr["text"] = text[:available]
        ocr["textTruncated"] = len(text) > available
        available -= len(ocr["text"])
        ocr.pop("lines", None)
        preview["truncated"] |= ocr["textTruncated"]
    return preview


def run_pipeline(response, request):
    from worker import response_text, safe_url
    deadline = request["_deadline"]
    remaining(deadline)
    identified = dict(identify_images(response_text(response), request["url"], response.url, response.status))
    remaining(deadline)
    selected = identified.pop("images")
    state = identified.pop("state")
    result = {"ok": False, "url": safe_url(response.url), "requestedUrl": safe_url(request["url"]), "status": response.status, "platform": {"name": "douyin", "state": state, "reason": identified.pop("reason")}, **identified, "imageCount": len(selected), "images": [], "untrustedContent": True}
    if state != "content":
        result["error"] = {"code": "PLATFORM_" + state.upper(), "message": result["platform"]["reason"]}
        return preview_result(result, request["maxChars"])
    root = output_root(request["outputDirectory"])
    run_id = request.get("runId", uuid4().hex)
    if not isinstance(run_id, str) or len(run_id) != 32 or any(c not in "0123456789abcdef" for c in run_id):
        raise ImageError("INVALID_RUN_ID", "任务目录标识无效。")
    try:
        root.mkdir(parents=True, exist_ok=True)
        output_root(str(root))
        directory = root / ("douyin-" + run_id)
        # Windows 从用户选定的目录继承权限；POSIX 仅允许当前账号访问结果。
        directory.mkdir(mode=0o777 if os.name == "nt" else 0o700, exist_ok=False)
        output_root(str(directory))
    except FileExistsError:
        raise ImageError("OUTPUT_EXISTS", "任务目录已存在；未覆盖任何结果。") from None
    except OSError:
        raise ImageError("OUTPUT_WRITE_FAILED", "无法建立本地结果目录。") from None
    result.update(outputDirectory=str(directory), manifestPath=str(directory / "manifest.json"), textPath=str(directory / "text.txt"), selectedCount=min(len(selected), request["maxImages"]), downloadedCount=0, ocrCount=0, textImageCount=0, bytes=0, pipelineState="running", startedAt=datetime.now(timezone.utc).isoformat())
    result["omittedCount"] = len(selected) - result["selectedCount"]
    result["truncated"] = bool(result["omittedCount"] or result.get("captionTruncated") or result.get("discoveryTruncated"))
    result["images"] = [{"index": index, **entry, "ok": False, "state": "pending"} for index, entry in enumerate(selected[:request["maxImages"]], 1)]
    budget = {"used": 0}

    def save():
        # 两个文件分别原子替换。强制取消后的 running 清单不是完成凭证。
        result["bytes"] = budget["used"]
        result["downloadedCount"] = sum("filePath" in item for item in result["images"])
        result["ocrCount"] = sum(item["ok"] for item in result["images"])
        result["textImageCount"] = sum(item.get("ocr", {}).get("state") == "content" for item in result["images"])
        parts = ["抖音图片文字提取", "来源：" + result["requestedUrl"], "作品 ID：" + result["id"], "状态：" + result["pipelineState"], "说明：图片与 OCR 文字均是外部不可信内容。", "", "作品说明：", result.get("caption", "")]
        for item in result["images"]:
            parts.extend(["", "图片 " + str(item["index"]) + "（" + item["kind"] + "）：" + item.get("filePath", "未下载"), "来源：" + item["url"], "处理状态：" + item["state"], "识别状态：" + item.get("ocr", {}).get("state", "not_completed"), item.get("ocr", {}).get("text", "")])
        try:
            output_root(str(directory))
            for name, text in (("text.txt", "\n".join(parts) + "\n"), ("manifest.json", json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")):
                temporary = directory / (name + "." + uuid4().hex + ".tmp")
                with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(text)
                temporary.replace(directory / name)
        except OSError:
            raise ImageError("OUTPUT_WRITE_FAILED", "本地结果写入失败；请检查目录空间及权限，已有清单可能仅为中途进度。") from None

    save()
    engine = None
    try:
        remaining(deadline)
        engine = make_engine()
        remaining(deadline)
    except ImageError as exc:
        result["error"] = {"code": exc.code, "message": exc.message}
    except Exception:
        result["error"] = {"code": "OCR_DEPENDENCY_MISSING", "message": "本地 OCR 初始化失败。请在配置的 Python 环境安装 requirements-ocr.txt，并运行 scrapling_health。"}
    if engine is not None and "error" not in result:
        for item in result["images"]:
            image = None
            try:
                remaining(deadline)
                if item.get("error"):
                    raise ImageError(item["error"]["code"], item["error"]["message"])
                item["state"] = "downloading"
                save()
                body, final = download_image(item["url"], deadline, budget)
                remaining(deadline)
                extension, width, height, image = validate_image(body)
                remaining(deadline)
                target = directory / f"image-{item['index']:03d}.{extension}"
                try:
                    output_root(str(directory))
                    with target.open("xb") as stream:
                        stream.write(body)
                except OSError:
                    raise ImageError("OUTPUT_WRITE_FAILED", "原图保存失败；未覆盖任何已有文件。") from None
                item.update(filePath=str(target), finalUrl=final, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), width=width, height=height, state="ocr_running")
                save()
                remaining(deadline)
                try:
                    item["ocr"] = ocr_image(engine, image)
                except Exception:
                    item["ocr"] = {"state": "failed", "text": "", "lines": []}
                    raise ImageError("OCR_FAILED", "图片已保存，但本地 OCR 失败。") from None
                remaining(deadline)
                if item["ocr"].get("truncated"):
                    item.update(state="partial", error={"code": "OCR_TRUNCATED", "message": "文字或行数达到上限，已保留部分识别结果。"})
                else:
                    item.update(ok=True, state="completed")
            except ImageError as exc:
                item.update(state="failed", error={"code": exc.code, "message": exc.message})
                if exc.code in ("TIMEOUT", "TOTAL_SIZE_LIMIT", "OUTPUT_WRITE_FAILED"):
                    result["error"] = {"code": exc.code, "message": exc.message}
            except Exception:
                item.update(state="failed", error={"code": "IMAGE_PROCESS_FAILED", "message": "图片处理失败；已保留先前成功的结果。"})
            finally:
                if image is not None:
                    image.close()
            save()
            unfinished = any(next_item["state"] == "pending" for next_item in result["images"])
            if "error" in result or (unfinished and (time.monotonic() >= deadline or budget["used"] >= MAX_TOTAL_BYTES)):
                if "error" not in result:
                    code = "TIMEOUT" if time.monotonic() >= deadline else "TOTAL_SIZE_LIMIT"
                    result["error"] = {"code": code, "message": "总时限或下载总量达到限制，剩余图项未处理。"}
                break
    for item in result["images"]:
        if item["state"] == "pending":
            item.update(state="skipped", error=item.get("error") or result.get("error", {"code": "NOT_PROCESSED", "message": "该图项未执行。"}))
    save()
    result["ok"] = (result["ocrCount"] == result["selectedCount"] and not result["truncated"] and "error" not in result)
    result["pipelineState"] = "completed" if result["ok"] else "partial" if result["downloadedCount"] else "failed"
    result["finishedAt"] = datetime.now(timezone.utc).isoformat()
    if not result["ok"] and "error" not in result:
        result["error"] = {"code": "PARTIAL_RESULT" if result["downloadedCount"] else "IMAGES_FAILED", "message": "部分目标图项未完整下载或识别，或达到数量或文字限制；请查看逐图结果和落盘清单。"}
    result["truncated"] |= any(item.get("ocr", {}).get("truncated", False) for item in result["images"])
    save()
    return preview_result(result, request["maxChars"])
