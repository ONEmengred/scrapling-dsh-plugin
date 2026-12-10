# Scrapling for DeepSeek Harness

A DeepSeek Harness Host bundle providing bounded HTTP and Chromium-backed page fetching through Scrapling. It exposes `scrapling_health` and `scrapling_fetch`; the Python worker runs as a separate process from the DSH Node Host.

## Capabilities and limits

- HTTP mode uses Scrapling `Fetcher`; `browser` and `stealth` use the installed Scrapling `StealthyFetcher` Chromium implementation.
- Extracts text, selected HTML, Markdown, attributes, or a JSON response body. CSS and XPath selectors, request headers, proxy, TLS verification, timeout and output bounds are supported.
- Recognizes public article/post/video-description pages from WeChat, Weibo, Zhihu, Xiaohongshu and Douyin, and product pages from Taobao/Tmall and JD. Platform results include a state and only count as content when target content is attributable to the requested URL.
- Parses only the response already returned by the fetcher, including supported embedded JSON and JSON-LD. It does not execute page-provided JavaScript, call secondary APIs, download video, transcribe media, persist a browser session, authenticate, solve CAPTCHAs, or bypass access controls.
- HTTP 200, metadata, recommendations, login forms, verification pages and application shells are not successful target-content results. Inspect `platform.state`; only `content` denotes content extracted by the adapter.
- Output size and item count are bounded. Check `truncated` when interpreting fields.

Respect each site's terms and robots policy. Requests, headers and proxy values may appear in tool arguments or conversation history; do not put secrets in them.

## Requirements and local setup

Python 3.10+ is required. Install the pinned direct dependencies into the Python interpreter configured for the bundle:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Windows, use `.venv/Scripts/python.exe` in place of `.venv/bin/python`. Browser modes also require Chromium installed for the same Scrapling/Patchright environment:

```sh
.venv/bin/python -m patchright install chromium
```

Set `PLAYWRIGHT_BROWSERS_PATH` before installing Chromium if using a custom cache, then configure DSH's `browserDirectory` to that same absolute directory. HTTP mode does not require Chromium. `scrapling_health` checks imports and the configured browser executable path; a present executable alone does not guarantee it can launch.

## Install in DSH

Install the plugin directory with DSH's Plugins UI or the `plugin_manager` available in the DSH session. Review the reported application result and warnings; module replacement may require a DSH restart. Do not modify the active profile manually. Configure `pythonExecutable` to the interpreter with the dependencies installed, and set `tempDirectory` and `browserDirectory` only when needed. Defaults and tool names remain compatible with `cordis.patch.yml`.

## Example tool calls

Check the configured runtime:

```json
{"tool":"scrapling_health","arguments":{}}
```

Fetch text from a public page:

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","format":"text","maxChars":8000}}
```

Render a JavaScript page (requires Chromium):

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","mode":"browser","waitSelector":"h1","format":"markdown","timeoutMs":45000}}
```

The values above are tool-call shapes, not shell commands. Browser-only wait options cannot be used with HTTP mode. JSON mode parses the original response body and does not run platform HTML analysis. Explicit CSS/XPath and HTML extraction preserve the ordinary `items` behavior.

## Platform validation

Platform adapters and offline fixtures do not guarantee live access. The maintained evidence record distinguishes prior network results from new release validation, includes exact native-tool URLs and arguments, and treats login/challenge/shell responses as blockers rather than successes: [docs/platform-verification.md](docs/platform-verification.md).

On 2026-12-10, the installed bundle was 0.2.0 and enabled/active, but native health and all seven native fetch calls failed with `WORKER_FAILED` (worker exit 2), without HTTP status, final URL or content. An independent fresh-process health check passed; that is diagnostic evidence only. DSH requires a restart after replacing an already loaded package. Fresh native health and platform-content verification remain blocked until that restart and repeat validation. Icon/detail/theme rendering and bilingual runtime display have not been visually verified.

## Development and release checks

Run from this directory:

```sh
python -B -m unittest -v test_worker.py test_platform_extract.py test_product_extract.py
node --check index.js
node --check scripts/release.mjs
python -B scripts/check.py
node scripts/release.mjs
```

The real-browser JavaScript fixture is opt-in with `SCRAPLING_TEST_BROWSERS=1`; it exercises a local fixture in both browser modes and does not prove access to public platforms. Release packaging uses the exact `package.json` file allowlist and writes a `.tgz` plus `SHA256SUMS` under `dist/`. See [docs/releasing.md](docs/releasing.md). Do not include workspace instructions, credentials, runtime caches, or unrelated workspace files in a release.
