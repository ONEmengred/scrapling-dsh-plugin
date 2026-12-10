"""One request per process: UTF-8 JSON stdin -> JSON stdout.

Scrapling 0.5.2 is imported lazily so health can diagnose missing dependencies.
maxChars bounds serialized extracted content plus title (metadata is excluded).
JSON truncation keeps keys/types and prunes entries or shortens string values.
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
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class WorkerError(Exception):
    def __init__(self, code: str, message: str, hint: str | None = None):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def safe_url(value):
    """Never expose URL userinfo, even on invalid-input/error paths."""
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
        raise WorkerError("INVALID_INPUT", f"{key} must be an integer from {minimum} to {maximum}.")
    return value


def validate(request):
    if not isinstance(request, dict):
        raise WorkerError("INVALID_INPUT", "Request must be a JSON object.")
    allowed = {"op", "url", "mode", "format", "css", "xpath", "attribute", "timeoutMs", "waitMs", "waitSelector", "networkIdle", "headers", "proxy", "maxChars", "maxItems", "verifyTls"}
    if set(request) - allowed:
        raise WorkerError("INVALID_INPUT", "Request contains unsupported fields.")
    op = request.get("op", "fetch")
    if op not in ("fetch", "health"):
        raise WorkerError("INVALID_INPUT", "op must be fetch or health.")
    if op == "health":
        return {"op": op}
    result = dict(request)
    result["op"] = op
    url = result.get("url")
    if not isinstance(url, str) or not url or len(url) > 8192 or any(c.isspace() or ord(c) < 32 for c in url):
        raise WorkerError("INVALID_URL", "Provide a valid HTTP or HTTPS URL.")
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError()
        parsed.port
    except ValueError:
        raise WorkerError("INVALID_URL", "URL must use HTTP or HTTPS, include a host, and contain no credentials.") from None
    result.setdefault("mode", "http")
    result.setdefault("format", "text")
    if result["mode"] not in ("http", "browser", "stealth"):
        raise WorkerError("INVALID_INPUT", "mode must be http, browser, or stealth.")
    if result["mode"] == "http" and (result.get("waitMs", 0) != 0 or "waitSelector" in result or result.get("networkIdle", False)):
        raise WorkerError("INVALID_INPUT", "waitMs, waitSelector, and networkIdle require browser or stealth mode.")
    if result["format"] not in ("text", "html", "markdown", "json"):
        raise WorkerError("INVALID_INPUT", "format must be text, html, markdown, or json.")
    for key in ("css", "xpath", "attribute", "waitSelector", "proxy"):
        if key in result and (not isinstance(result[key], str) or not result[key].strip()):
            raise WorkerError("INVALID_INPUT", f"{key} must be a nonempty string.")
    if result.get("css") and result.get("xpath"):
        raise WorkerError("INVALID_INPUT", "Use at most one of css and xpath.")
    if result.get("attribute") and not (result.get("css") or result.get("xpath")):
        raise WorkerError("INVALID_INPUT", "attribute requires css or xpath.")
    if result["format"] == "json" and any(result.get(k) for k in ("css", "xpath", "attribute")):
        raise WorkerError("INVALID_INPUT", "JSON format parses the response body; omit selectors and attribute.")
    for key in ("verifyTls", "networkIdle"):
        if key in result and type(result[key]) is not bool:
            raise WorkerError("INVALID_INPUT", f"{key} must be a boolean.")
    headers = result.get("headers", {})
    if not isinstance(headers, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", k) or "\n" in v or "\r" in v or "\x00" in v for k, v in headers.items()):
        raise WorkerError("INVALID_INPUT", "headers must map valid header names to single-line strings.")
    for key, default, minimum, maximum in (("timeoutMs", 30000, 1000, 120000), ("waitMs", 0, 0, 30000), ("maxChars", 20000, 100, 200000), ("maxItems", 50, 1, 200)):
        result[key] = integer(result, key, default, minimum, maximum)
    return result


def health():
    result = {"ok": True, "pythonVersion": platform.python_version(), "scraplingVersion": None, "browserAvailable": False, "browserExecutable": None, "browserDirectory": os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or None}
    try:
        result["scraplingVersion"] = importlib.metadata.version("scrapling")
        from scrapling.fetchers import Fetcher, StealthyFetcher  # noqa: F401 - resolve lazy imports and fetcher dependencies
        import markdownify  # noqa: F401 - required by markdown extraction
    except (ImportError, importlib.metadata.PackageNotFoundError):
        return fail("DEPENDENCY_MISSING", "Scrapling fetcher dependencies are unavailable.", 'Install scrapling[fetchers]==0.5.2 and markdownify>=1.2.4 in the configured Python environment.', **{k: v for k, v in result.items() if k != "ok"})
    try:
        from patchright.sync_api import sync_playwright
        with sync_playwright() as engine:
            executable = engine.chromium.executable_path
            result["browserExecutable"] = executable
            result["browserAvailable"] = Path(executable).is_file()
    except Exception:
        # HTTP remains usable when the optional Chromium runtime is absent.
        result["browserHint"] = "Install Chromium using this plugin's configured Python and browserDirectory (PLAYWRIGHT_BROWSERS_PATH); see the README browser setup."
    if not result["browserAvailable"]:
        result["browserHint"] = "Install Chromium using this plugin's configured Python and browserDirectory (PLAYWRIGHT_BROWSERS_PATH); see the README browser setup."
    return result


def fetch_response(request):
    from scrapling.fetchers import Fetcher, StealthyFetcher
    if request["mode"] == "http":
        return Fetcher.get(request["url"], timeout=request["timeoutMs"] / 1000, retries=1, headers=request.get("headers", {}), proxy=request.get("proxy"), verify=request.get("verifyTls", True))
    # Scrapling 0.5.2 exposes one Chromium fetcher: browser and stealth are
    # supported aliases for StealthyFetcher. Neither enables challenge solving.
    return StealthyFetcher.fetch(request["url"], headless=True, timeout=request["timeoutMs"], wait=request["waitMs"], wait_selector=request.get("waitSelector"), network_idle=request.get("networkIdle", False), extra_headers=request.get("headers", {}), proxy=request.get("proxy"), google_search=False, solve_cloudflare=False, additional_args={"ignore_https_errors": not request.get("verifyTls", True)})


_OMIT = object()


def bounded_json(value, budget, max_items):
    """Return a valid JSON subtree and whether data was omitted, in O(output)."""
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
                # Preserve a prefix instead of silently jumping over a value.
                truncated |= index + 1 < len(value)
                break
        return output, truncated
    if len(compact(value)) <= budget:
        return value, False
    return _OMIT, True


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def invalid_constant(value):
    raise ValueError("Non-JSON numeric constant")


def response_text(response):
    body = response.body
    if isinstance(body, bytes):
        return body.decode(response.encoding or "utf-8", errors="replace")
    return str(body)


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
            return fail("INVALID_JSON", "Response body is not valid JSON.", **{k: v for k, v in result.items() if k != "ok"}, truncated=title_cut)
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
                    result["error"] = {"code": "HTTP_ERROR", "message": f"Server returned HTTP {response.status}."}
                return result
        try:
            if request.get("css"):
                nodes = response.css(request["css"])
            elif request.get("xpath"):
                # Scrapling 0.5.2's list converter cannot wrap scalar XPath
                # values. Keep its public API for node sets and support scalar
                # string/count/boolean expressions through its lxml tree.
                raw_nodes = response._root.xpath(request["xpath"])
                nodes = response.xpath(request["xpath"]) if isinstance(raw_nodes, list) else [raw_nodes]
            else:
                nodes = [response]
        except Exception:
            raise WorkerError("INVALID_SELECTOR", "CSS or XPath expression is invalid.", "Use a valid CSS selector or XPath expression.") from None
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
                    raise WorkerError("INVALID_SELECTOR", "attribute requires an element selector, not a scalar XPath expression.")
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
        result["error"] = {"code": "HTTP_ERROR", "message": f"Server returned HTTP {response.status}."}
    return result


def dispatch(request):
    fields = {"url": safe_url(request.get("url"))} if isinstance(request, dict) else {}
    try:
        options = validate(request)
        if options["op"] == "health":
            return health()
        fields.update(mode=options["mode"], format=options["format"])
        response = fetch_response(options)
        return extract(response, options)
    except WorkerError as exc:
        return fail(exc.code, exc.message, exc.hint, **fields)
    except ImportError:
        return fail("DEPENDENCY_MISSING", "A required Python dependency is unavailable.", "Run health and install the reported dependencies in the configured Python environment.", **fields)
    except Exception as exc:
        # Upstream messages can embed proxies, authorization headers, or URLs.
        # Classify using them internally but never return/log the original text.
        name, message = type(exc).__name__.lower(), str(exc).lower()
        if "timeout" in name or "timed out" in message or "timeout" in message:
            code, message = "TIMEOUT", "The request or browser wait exceeded its timeout."
        elif "executable doesn't exist" in message or "browser was not found" in message:
            return fail("BROWSER_MISSING", "Chromium runtime is unavailable.", "Install Chromium using this plugin's configured Python and browserDirectory (PLAYWRIGHT_BROWSERS_PATH); see the README browser setup.", **fields)
        else:
            code, message = "FETCH_FAILED", "The request could not be completed."
        logging.getLogger(__name__).warning("Worker operation failed (%s).", type(exc).__name__)
        return fail(code, message, "Check connectivity, TLS, proxy configuration, and the selected mode.", **fields)


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    # Imports and fetchers may print; stdout belongs exclusively to the protocol.
    protocol_out = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
        # Upstream exception logging can include proxy credentials and headers.
        # We emit our own sanitized diagnostics in dispatch instead.
        logging.getLogger("scrapling").disabled = True
        try:
            raw = sys.stdin.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError()
            request = json.loads(raw)
        except (ValueError, RecursionError):
            result = fail("INVALID_INPUT", "stdin must contain one JSON object, at most 2,000,000 characters.")
        else:
            result = dispatch(request)
    protocol_out.write(compact(result) + "\n")
    protocol_out.flush()


if __name__ == "__main__":
    main()
