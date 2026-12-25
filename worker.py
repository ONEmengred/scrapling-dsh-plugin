"""每个进程处理一次 UTF-8 JSON 请求并返回单个 JSON 对象。

延迟导入 Scrapling（当前固定 0.5.4），以便健康检查诊断依赖缺失。
maxChars 限制提取内容与标题的序列化总长，元数据单独有界。
JSON 截断保留键和类型，按顺序裁剪条目或字符串。
"""
from __future__ import annotations

import contextlib
import importlib.metadata
import json
import logging
import math
import os
import platform
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class WorkerError(Exception):
    def __init__(self, code: str, message: str, hint: str | None = None):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def safe_url(value):
    """所有结果与错误路径都移除 URL 中的用户凭据。"""
    if not isinstance(value, str):
        return ""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if ":" in host:
            host = "[" + host + "]"
        if parsed.port:
            host += ":" + str(parsed.port)
        return urlunsplit((parsed.scheme, host, parsed.path, parsed.query, parsed.fragment))[:8192]
    except ValueError:
        return ""


def fail(code, message, hint=None, **fields):
    error = {"code": code, "message": message}
    if hint:
        error["hint"] = hint
    return {"ok": False, **fields, "error": error}


def integer(request, key, default, minimum, maximum):
    value = request.get(key, default)
    if type(value) is not int or not minimum <= value <= maximum:
        raise WorkerError("INVALID_INPUT", f"{key} 必须为 {minimum} 到 {maximum} 范围内的整数。")
    return value


def validate_images(request):
    allowed = {"op", "url", "mode", "outputDirectory", "maxImages", "maxChars", "timeoutMs", "totalTimeoutMs", "waitMs", "runId"}
    if set(request) - allowed:
        raise WorkerError("INVALID_INPUT", "图片工具包含不支持的字段；不接受请求头、代理或额外接口地址。")
    result = dict(request)
    from platform_extract import parse_douyin_work_url
    if parse_douyin_work_url(result.get("url"), allow_short=True) is None:
        raise WorkerError("INVALID_URL", "请提供抖音公开 HTTPS 作品路径或短链；不接受主页、接口、凭据或冲突的作品标识。")
    result.setdefault("mode", "browser")
    if result["mode"] not in ("http", "browser", "stealth"):
        raise WorkerError("INVALID_INPUT", "mode 必须为 http、browser 或 stealth。")
    for key, default, minimum, maximum in (("timeoutMs", 30000, 1000, 120000), ("totalTimeoutMs", 120000, 5000, 300000), ("waitMs", 0, 0, 10000), ("maxImages", 20, 1, 30), ("maxChars", 12000, 100, 50000)):
        result[key] = integer(result, key, default, minimum, maximum)
    if result["mode"] == "http" and result["waitMs"]:
        raise WorkerError("INVALID_INPUT", "HTTP 模式不支持 waitMs。")
    run_id = result.get("runId")
    if run_id is not None and (not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id)):
        raise WorkerError("INVALID_INPUT", "runId 必须是内部生成的 32 位十六进制标识。")
    from douyin_images import ImageError, output_root
    try:
        result["outputDirectory"] = str(output_root(result.get("outputDirectory")))
    except ImageError as exc:
        raise WorkerError(exc.code, exc.message) from None
    result.update(op="douyin_images", format="text", networkIdle=False, verifyTls=True)
    return result


def validate(request):
    if not isinstance(request, dict):
        raise WorkerError("INVALID_INPUT", "请求必须是 JSON 对象。")
    op = request.get("op", "fetch")
    if op == "douyin_images":
        return validate_images(request)
    allowed = {"op", "url", "mode", "format", "css", "xpath", "attribute", "timeoutMs", "waitMs", "waitSelector", "networkIdle", "headers", "proxy", "maxChars", "maxItems", "verifyTls"}
    if set(request) - allowed:
        raise WorkerError("INVALID_INPUT", "请求包含不支持的字段。")
    if op not in ("fetch", "health"):
        raise WorkerError("INVALID_INPUT", "op 必须为 fetch、health 或 douyin_images。")
    if op == "health":
        return {"op": op}
    result = dict(request)
    result["op"] = op
    url = result.get("url")
    if not isinstance(url, str) or not url or len(url) > 8192 or any(c.isspace() or ord(c) < 32 for c in url):
        raise WorkerError("INVALID_URL", "请提供有效的 HTTP 或 HTTPS URL。")
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError()
        parsed.port
    except ValueError:
        raise WorkerError("INVALID_URL", "URL 必须使用 HTTP 或 HTTPS，包含主机名且不能包含凭据。") from None
    result.setdefault("mode", "http")
    result.setdefault("format", "text")
    if result["mode"] not in ("http", "browser", "stealth"):
        raise WorkerError("INVALID_INPUT", "mode 必须为 http、browser 或 stealth。")
    if result["mode"] == "http" and (result.get("waitMs", 0) != 0 or "waitSelector" in result or result.get("networkIdle", False)):
        raise WorkerError("INVALID_INPUT", "waitMs、waitSelector 和 networkIdle 仅适用于 browser 或 stealth 模式。")
    if result["format"] not in ("text", "html", "markdown", "json"):
        raise WorkerError("INVALID_INPUT", "format 必须为 text、html、markdown 或 json。")
    for key in ("css", "xpath", "attribute", "waitSelector", "proxy"):
        if key in result and (not isinstance(result[key], str) or not result[key].strip()):
            raise WorkerError("INVALID_INPUT", f"{key} 必须为非空字符串。")
    if result.get("css") and result.get("xpath"):
        raise WorkerError("INVALID_INPUT", "css 与 xpath 最多只能提供一个。")
    if result.get("attribute") and not (result.get("css") or result.get("xpath")):
        raise WorkerError("INVALID_INPUT", "attribute 必须与 css 或 xpath 一起使用。")
    if result["format"] == "json" and any(result.get(k) for k in ("css", "xpath", "attribute")):
        raise WorkerError("INVALID_INPUT", "JSON 格式直接解析响应正文，不能同时使用选择器或 attribute。")
    for key in ("verifyTls", "networkIdle"):
        if key in result and type(result[key]) is not bool:
            raise WorkerError("INVALID_INPUT", f"{key} 必须为布尔值。")
    headers = result.get("headers", {})
    if not isinstance(headers, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", k) or "\n" in v or "\r" in v or "\x00" in v for k, v in headers.items()):
        raise WorkerError("INVALID_INPUT", "headers 必须将有效请求头名称映射到单行字符串。")
    for key, default, minimum, maximum in (("timeoutMs", 30000, 1000, 120000), ("waitMs", 0, 0, 30000), ("maxChars", 20000, 100, 200000), ("maxItems", 50, 1, 200)):
        result[key] = integer(result, key, default, minimum, maximum)
    return result


BROWSER_HINT = "请使用插件配置的 Python 安装 Chromium，并将 browserDirectory 与 PLAYWRIGHT_BROWSERS_PATH 指向同一目录；详见自述。"


def find_chromium_executable():
    """按 Patchright 自带的浏览器修订号检查本地缓存，不启动驱动或浏览器。"""
    try:
        from importlib.resources import files

        package = files("patchright")
        manifest = json.loads(package.joinpath("driver", "package", "browsers.json").read_text(encoding="utf-8"))
        revision = next(item["revision"] for item in manifest["browsers"] if item.get("name") == "chromium")
        if not isinstance(revision, (str, int)):
            return None
        configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        if configured == "0":
            cache = Path(str(package.joinpath("driver", "package"))) / ".local-browsers"
        elif configured:
            cache = Path(configured)
        elif sys.platform == "win32":
            cache = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ms-playwright"
        elif sys.platform == "darwin":
            cache = Path.home() / "Library" / "Caches" / "ms-playwright"
        else:
            cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "ms-playwright"
    except (ImportError, OSError, ValueError, KeyError, StopIteration, TypeError):
        return None

    browser = cache / f"chromium-{revision}"
    if sys.platform == "win32":
        candidates = (browser / "chrome-win" / "chrome.exe", browser / "chrome-win64" / "chrome.exe")
    elif sys.platform == "darwin":
        candidates = (
            browser / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium",
            browser / "chrome-mac" / "Google Chrome for Testing.app" / "Contents" / "MacOS" / "Google Chrome for Testing",
        )
    else:
        candidates = (browser / "chrome-linux" / "chrome",)
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def health():
    from douyin_images import ocr_health
    from admissions_documents import health as admissions_health
    result = {"admissions": admissions_health(), "ok": True, "pythonVersion": platform.python_version(), "scraplingVersion": None, "browserAvailable": False, "browserExecutable": None, "browserDirectory": os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or None, "browserLaunchTested": False, "ocr": ocr_health()}
    try:
        result["scraplingVersion"] = importlib.metadata.version("scrapling")
        from scrapling.fetchers import Fetcher, StealthyFetcher  # noqa: F401 - 解析延迟导入并检查抓取依赖
        import markdownify  # noqa: F401 - Markdown 提取依赖
    except (ImportError, importlib.metadata.PackageNotFoundError):
        return fail("DEPENDENCY_MISSING", "Scrapling 抓取依赖不可用。", '请在配置的 Python 环境安装 requirements.txt 中的依赖。', **{k: v for k, v in result.items() if k != "ok"})
    executable = find_chromium_executable()
    if executable is not None:
        result["browserExecutable"] = str(executable)
        result["browserAvailable"] = True
    if not result["browserAvailable"]:
        result["browserHint"] = BROWSER_HINT
    return result


def fetch_response(request):
    from scrapling.fetchers import Fetcher, StealthyFetcher
    if request["mode"] == "http":
        # 本机出口偶发 TLS/连接重置：在调用总时限内最多尝试 3 次，单次超时按总时限三等分。
        attempts = 3
        attempt_timeout = max(0.5, request["timeoutMs"] / 1000 / attempts)
        return Fetcher.get(request["url"], timeout=attempt_timeout, retries=attempts, retry_delay=1, headers=request.get("headers", {}), proxy=request.get("proxy"), verify=request.get("verifyTls", True))
    # Scrapling 0.5.4 的 browser 和 stealth 均使用 StealthyFetcher。
    # 不启用验证破解。
    return StealthyFetcher.fetch(request["url"], headless=True, timeout=request["timeoutMs"], wait=request["waitMs"], wait_selector=request.get("waitSelector"), network_idle=request.get("networkIdle", False), extra_headers=request.get("headers", {}), proxy=request.get("proxy"), google_search=False, solve_cloudflare=False, additional_args={"ignore_https_errors": not request.get("verifyTls", True)})


_OMIT = object()


def bounded_json(value, budget, max_items):
    """在输出量级的时间内返回有效 JSON 子树及是否存在省略。"""
    if isinstance(value, str):
        encoded = compact(value)
        if len(encoded) <= budget:
            return value, False
        if budget < 2:
            return _OMIT, True
        low, high = 0, min(len(value), budget)
        while low < high:
            middle = (low + high + 1) // 2
            if len(compact(value[:middle])) <= budget:
                low = middle
            else:
                high = middle - 1
        return value[:low], True
    if isinstance(value, (list, dict)):
        if budget < 2:
            return _OMIT, True
        output = [] if isinstance(value, list) else {}
        used, truncated = 2, False
        entries = enumerate(value) if isinstance(value, list) else value.items()
        for index, (key, child) in enumerate(entries):
            if index >= max_items:
                truncated = True
                break
            overhead = (1 if output else 0) + (len(compact(key)) + 1 if isinstance(value, dict) else 0)
            remaining = budget - used - overhead
            limited, cut = bounded_json(child, remaining, max_items)
            if limited is _OMIT:
                truncated = True
                break
            if isinstance(output, list):
                output.append(limited)
            else:
                output[key] = limited
            used += overhead + len(compact(limited))
            truncated |= cut
            if cut:
                # 保留连续前缀，不静默跳过中间字段。
                truncated |= index + 1 < len(value)
                break
        return output, truncated
    if len(compact(value)) <= budget:
        return value, False
    return _OMIT, True


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON 数字必须为有限值")
    return number


def invalid_constant(value):
    raise ValueError("JSON 不支持该数字常量")


def response_text(response):
    body = response.body
    if isinstance(body, bytes):
        return body.decode(response.encoding or "utf-8", errors="replace")
    return str(body)


def http_error(status):
    return {"code": "HTTP_ERROR", "message": f"服务器返回 HTTP {status}。"}


def extract(response, request):
    title_nodes = response.css("title::text")
    title = str(title_nodes[0].get()) if title_nodes else ""
    title_limit = min(512, request["maxChars"] // 10)
    title, title_cut = bounded_json(title, title_limit, request["maxItems"])
    budget = request["maxChars"] - len(compact(title))
    result = {"ok": response.status < 400, "url": safe_url(response.url), "status": response.status, "mode": request["mode"], "format": request["format"], "contentType": str(next((v for k, v in response.headers.items() if k.lower() == "content-type"), ""))[:256], "title": title}
    if request["format"] == "json":
        try:
            data = json.loads(response_text(response), parse_constant=invalid_constant, parse_float=finite_float)
        except (ValueError, RecursionError):
            return fail("INVALID_JSON", "响应正文不是有效 JSON。", **{k: v for k, v in result.items() if k != "ok"}, truncated=title_cut)
        result["matchedCount"] = len(data) if isinstance(data, (list, dict)) else 1
        limited, cut = bounded_json(data, budget, request["maxItems"])
        result["data"] = None if limited is _OMIT else limited
        result["truncated"] = title_cut or cut
    else:
        from platform_extract import analyze_platform
        analysis = analyze_platform(response_text(response), request["url"], safe_url(response.url), response.status)
        if analysis:
            result["platform"] = {key: analysis[key] for key in ("name", "state", "reason")}
            if analysis["state"] != "content":
                result["ok"] = False
                result["error"] = {"code": "PLATFORM_" + analysis["state"].upper(), "message": analysis["reason"]}
            if request["format"] in ("text", "markdown") and not (request.get("css") or request.get("xpath")):
                data = analysis["data"]
                limited, cut = bounded_json(data, budget, request["maxItems"])
                result.update(data={} if limited is _OMIT else limited, matchedCount=1 if data and analysis["state"] == "content" else 0, truncated=title_cut or cut)
                if response.status >= 400:
                    result["error"] = http_error(response.status)
                return result
        try:
            if request.get("css"):
                nodes = response.css(request["css"])
            elif request.get("xpath"):
                # Scrapling 0.5.4 不能直接包装 XPath 标量；节点集使用公开 API，
                # string/count/boolean 标量通过它已有的 lxml 树读取。
                raw_nodes = response._root.xpath(request["xpath"])
                nodes = response.xpath(request["xpath"]) if isinstance(raw_nodes, list) else [raw_nodes]
            else:
                nodes = [response]
        except Exception:
            raise WorkerError("INVALID_SELECTOR", "CSS 或 XPath 表达式无效。", "请提供有效的 CSS 选择器或 XPath 表达式。") from None
        if not isinstance(nodes, (list, tuple)):
            nodes = [nodes]
        result["matchedCount"] = len(nodes)
        items, used, cut = [], 2, False
        for index, node in enumerate(nodes):
            if index >= request["maxItems"]:
                cut = True
                break
            if request.get("attribute"):
                if not hasattr(node, "attrib"):
                    raise WorkerError("INVALID_SELECTOR", "attribute 需要元素选择器，不能用于 XPath 标量。")
                value = str(node.attrib.get(request["attribute"], ""))
            elif not hasattr(node, "get_all_text"):
                value = str(node)
            elif request["format"] == "text":
                value = str(node.get_all_text(separator="\n", strip=True)).strip()
            elif request["format"] == "html":
                value = str(node.html_content) if request.get("css") or request.get("xpath") else response_text(response)
            else:
                from bs4 import BeautifulSoup
                from markdownify import markdownify
                document = BeautifulSoup(str(node.html_content), "html.parser")
                for hidden in document.select("script, style, noscript, template"):
                    hidden.decompose()
                value = markdownify(str(document), heading_style="ATX").strip()
            remaining = budget - used - (1 if items else 0)
            limited, item_cut = bounded_json(value, remaining, request["maxItems"])
            if limited is _OMIT:
                cut = True
                break
            items.append(limited)
            used += len(compact(limited)) + (1 if len(items) > 1 else 0)
            cut |= item_cut
            if item_cut:
                break
        result.update(items=items, truncated=title_cut or cut or len(items) < len(nodes))
    if response.status >= 400:
        result["error"] = http_error(response.status)
    return result


def dispatch(request):
    admission_request = isinstance(request, dict) and request.get('op') == 'admissions'
    fields = {"url": safe_url(request.get("url"))} if isinstance(request, dict) and not admission_request else {}
    try:
        if admission_request:
            from admissions import run
            return run(request)
        options = validate(request)
        if options["op"] == "health":
            return health()
        if options["op"] == "douyin_images":
            from douyin_images import ImageError, run_pipeline
            options["_deadline"] = time.monotonic() + options["totalTimeoutMs"] / 1000
            options["timeoutMs"] = min(options["timeoutMs"], options["totalTimeoutMs"])
            options["waitMs"] = min(options["waitMs"], max(0, options["totalTimeoutMs"] - options["timeoutMs"]))
            response = fetch_response(options)
            fields.update(url=safe_url(response.url), status=response.status)
            try:
                return run_pipeline(response, options)
            except ImageError as exc:
                return fail(exc.code, exc.message, **fields)
        fields.update(mode=options["mode"], format=options["format"])
        response = fetch_response(options)
        return extract(response, options)
    except WorkerError as exc:
        return fail(exc.code, exc.message, exc.hint, **fields)
    except ImportError:
        return fail("DEPENDENCY_MISSING", "所需的 Python 依赖不可用。", "请运行健康检查，并在配置的 Python 环境安装提示的依赖。", **fields)
    except Exception as exc:
        # 上游错误可能包含代理、请求头或凭据；只在内部分类，绝不返回原文。
        name, message = type(exc).__name__.lower(), str(exc).lower()
        if "timeout" in name or "timed out" in message or "timeout" in message:
            code, message = "TIMEOUT", "请求或浏览器等待超过时限。"
        elif "executable doesn't exist" in message or "browser was not found" in message:
            return fail("BROWSER_MISSING", "Chromium 运行环境不可用。", BROWSER_HINT, **fields)
        else:
            code, message = "FETCH_FAILED", "请求未能完成。"
        logging.getLogger(__name__).warning("Worker 操作失败（%s）。", type(exc).__name__)
        return fail(code, message, "请检查网络连接、TLS、代理配置及所选模式。", **fields)


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    # 导入和抓取库可能打印日志；stdout 专用于单个 JSON 协议结果。
    protocol_out = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
        # 禁止上游异常日志泄漏代理和请求头；由 dispatch 输出脱敏诊断。
        logging.getLogger("scrapling").disabled = True
        try:
            raw = sys.stdin.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError()
            request = json.loads(raw)
        except (ValueError, RecursionError):
            result = fail("INVALID_INPUT", "stdin 必须包含一个 JSON 对象，最多 2,000,000 字符。")
        else:
            result = dispatch(request)
    protocol_out.write(compact(result) + "\n")
    protocol_out.flush()


if __name__ == "__main__":
    main()
