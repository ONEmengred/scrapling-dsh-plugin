# Platform verification record

This record separates fixture coverage from live, native DSH tool outcomes. A status code alone is not a content success: only `ok: true` with `platform.state: "content"` and actual target-specific body/description or attributable product title plus price/details counts. Results describe only the cited URL, parameters and time; they do not promise future or general site access.

## Prior baseline (2026-12-07, Asia/Shanghai)

These were direct `scrapling_fetch` invocations through DSH, before the 0.2.0 package validation. `format` was `text`, `timeoutMs` was 20000, and `maxItems` used the default 50 unless stated. They are historical evidence, not the results of a future run.

| Platform / exact target | Mode and maxChars | Prior native outcome | Evidence / limitation |
| --- | --- | --- | --- |
| [WeChat article](https://mp.weixin.qq.com/s/Ilokx5VNSYjgnf2TqBh2MA) | `http`, 8000 | HTTP 200, `ok: true`, `content` | Article title “欢迎来到科技老王TechD”, author 王浩辰, account 科技老王TechD, body and two image URLs; `source: wechat-dom`. |
| [Weibo detail](https://weibo.com/2/detail/5371997196650589) | `http`, 6000 | HTTP 200, `ok: true`, `content` | Target post ID matched; author 数字中国建设峰会 and post body; `source: weibo-dom`. |
| [Zhihu answer](https://www.zhihu.com/question/550824549/answer/2655856733) | `browser`, `waitMs: 1500`, 6000 | HTTP 200, `ok: true`, `content` | Target answer ID 2655856733, answer author 桔了个仔 and actual answer body; `source: zhihu-state`. |
| [Xiaohongshu note](https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb) | `http`, 6000 | HTTP 200, `ok: false`, `unavailable` | Final URL was site `/404`; business error code 300031; no target content. This response alone does not prove deletion. |
| [Douyin video page](https://www.douyin.com/video/7650540226531717595) | `http`, 6000 | HTTP 200, `ok: false`, `shell_only` | Application shell and target ID only; no video description. The separate [share page](https://www.iesdouyin.com/share/video/7650540226531717595/) in browser mode with `waitMs: 1500` timed out without HTTP status/final URL. |
| [Taobao item](https://item.taobao.com/item.htm?id=637859069133) | `http`, 6000 | HTTP 200, `ok: false`, `login_required` | Returned page contained explicit `window._config_` login action; browser baseline also redirected to sign-in. No product title/price/details. |
| [JD item](https://item.jd.com/100230169043.html) | `http` and `browser`, 6000 | HTTP 200, `ok: false`; `shell_only` / `login_required` | HTTP returned shell and item ID only; browser ended at `passport.jd.com/new/login.aspx`. No actual product content. |

## 0.2.0 native DSH results (2026-12-10, Asia/Shanghai)

The installed bundle reports version `0.2.0`; its plugin row is enabled and active. Direct `scrapling_health` returned the failure below. Each of the seven native `scrapling_fetch` calls also returned the same failure before producing a response:

```json
{"ok":false,"error":{"code":"WORKER_FAILED","message":"Scrapling worker exited with code 2.","hint":"Run scrapling_health and check Python dependencies."}}
```

All explicitly supplied arguments are recorded below. No call supplied headers, credentials, a proxy, a selector, or a TLS override; `maxItems` used the configured default 50. The current Host module generation could not be confirmed as freshly loaded, so these failures do not establish the behavior of a fresh 0.2.0 runtime.

| Platform / exact target | Exact `scrapling_fetch` arguments | Native result |
| --- | --- | --- |
| WeChat | `{"url":"https://mp.weixin.qq.com/s/Ilokx5VNSYjgnf2TqBh2MA","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| Weibo | `{"url":"https://weibo.com/2/detail/5371997196650589","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| Zhihu | `{"url":"https://www.zhihu.com/question/550824549/answer/2655856733","mode":"browser","waitMs":1500,"format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| Xiaohongshu | `{"url":"https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| Douyin | `{"url":"https://www.douyin.com/video/7650540226531717595","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| Taobao | `{"url":"https://item.taobao.com/item.htm?id=637859069133","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |
| JD | `{"url":"https://item.jd.com/100230169043.html","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`, `WORKER_FAILED`, exit 2 |

For all seven calls, HTTP status, final URL, `platform.state` and content fields were absent. No fresh platform content success is claimed, and these failures do not establish a site's current access policy or availability. The historical rows above remain historical.

A separate, fresh Node process imported the installed entry point with the configured local interpreter and browser directory. Its worker health returned `ok: true`, Python `3.12.14`, Scrapling `0.5.2`, and `browserAvailable: true`. This independent diagnostic is not a native DSH tool success or a platform-content test. It suggests a Host module/runtime mismatch; a cached worker path from the earlier installation is a hypothesis, not a confirmed cause.

The installed DSH documentation states that replacing a loaded package requires a restart to load a fresh JavaScript module generation. Restart DSH, run native `scrapling_health`, then repeat these exact calls and append the resulting status/final URL, platform state and attributable fields. Until that happens, fresh 0.2.0 native validation remains blocked. Do not attempt login, CAPTCHA solving, signature bypass, secondary API requests, or browser refusal bypass.

## Result model and interpretation

- Article/post/video descriptions and product fields are parsed from the response DOM, recognized embedded JSON, and matching JSON-LD only. No page script is evaluated and no secondary request is made.
- Product success requires a title attributed to product DOM, JD mobile state for the requested matching SKU, or matching JSON-LD, plus a numeric real price or attributable details. Login-required or masked prices are reported as such, never fabricated.
- Platform `state: "content"` is the sole content-success state. `metadata_only`, `login_required`, `challenge`, `access_denied`, `unavailable`, `shell_only` and `empty` are not content success. Network timeout/fetch failure can have no status or platform state.
- Offline tests validate parser behavior and regression safety; they do not demonstrate a public platform response.
