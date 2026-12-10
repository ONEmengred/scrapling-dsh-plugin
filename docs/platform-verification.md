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

The installed DSH documentation states that replacing a loaded package requires a restart to load a fresh JavaScript module generation. At the time of the failures above, fresh 0.2.0 native validation was blocked pending restart. The later restart and focused observations below supersede that pending state. Do not attempt login, CAPTCHA solving, signature bypass, secondary API requests, or browser refusal bypass.

## Later 0.2.0 restart and focused diagnosis (2026-12-10, Asia/Shanghai)

After the user confirmed restarting DSH, native health passed and seven direct native fetches produced responses. WeChat, Weibo and Zhihu returned attributable target content; Xiaohongshu remained `unavailable` with business error 300031, Douyin HTTP mode returned `shell_only`, Taobao required login, and JD returned a shell. These are later observations, not reruns for 0.2.1.

A subsequent focused native browser call to the original Douyin target returned HTTP 200 and `metadata_only` in 0.2.0. An explicit HTML/XPath diagnosis found exactly one `h1` containing the actual video caption, plus a canonical URL for target `7650540226531717595`; the streamed `aweme` value was null. The missing rendered-DOM branch, rather than the script scan limit, explains this observed omission. The diagnostic call was:

```json
{"url":"https://www.douyin.com/video/7650540226531717595","mode":"browser","format":"html","xpath":"//h1 | //script[@type='application/ld+json' and not(contains(.,'BreadcrumbList'))]","maxChars":18000,"maxItems":20,"timeoutMs":20000,"waitMs":1500}
```

The returned caption was “科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网”. The selected response had `matchedCount: 1` and `truncated: false`. This is native DOM diagnostic evidence; it was not yet a structured content-success result from the updated adapter. Xiaohongshu browser mode still returned `/404?…error_code=300031`, no target note body, and `ok: false`.

## 0.2.1 focused validation (2026-12-10, Asia/Shanghai)

The fix requires a matching target canonical/OG identity, a unique `h1`, and caption/title agreement before accepting Douyin DOM text. Embedded state keeps precedence; HTTP denial, login, challenge and unavailable states still clear content. Xiaohongshu 300031 remains an unavailable result and explicitly does not establish note deletion.

The 0.2.1 package was installed through `plugin_manager`. The successful response reported `changed: true`, `application: "applied"`, `version: "0.2.1"` and `warnings: []`; the package-manager log separately reported a deprecated transitive dependency and peer-dependency warnings. An earlier install invocation failed before changing anything because it supplied an empty registry value; the corrected invocation used a valid HTTPS registry. No restart was requested by that successful response. The direct calls below demonstrate the updated Python extraction branches; they do not claim a fresh JavaScript module generation.

These were the only two public-platform calls for this focused 0.2.1 validation. No headers, credentials, proxy, selector, TLS override, secondary API request or page-script evaluation was supplied. Each complete tool response is recorded below; `truncated` is false for both. The other five platforms were not rerun for this patch release.

### Douyin: target caption obtained

Exact native `scrapling_fetch` arguments:

```json
{"url":"https://www.douyin.com/video/7650540226531717595","mode":"browser","format":"text","waitMs":1500,"timeoutMs":20000,"maxChars":6000,"maxItems":20}
```

Complete native response:

```json
{"ok":true,"url":"https://www.douyin.com/video/7650540226531717595","status":200,"mode":"browser","format":"text","contentType":"text/html","title":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网 - 抖音","platform":{"name":"douyin","state":"content","reason":""},"data":{"kind":"video","id":"7650540226531717595","text":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网","source":"douyin-dom","description":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网 - 二哈和他的白猫师尊于20260613发布在抖音，已经收获了5585个喜欢，来抖音，记录美好生活！"},"matchedCount":1,"truncated":false}
```

This meets the target-content criterion for this URL and call: `ok: true`, `platform.state: "content"`, matching video ID, and actual caption in `data.text` from `douyin-dom`. The description is additional metadata, not the basis of success.

### Xiaohongshu: upstream 300031 remains unresolved

Exact native `scrapling_fetch` arguments:

```json
{"url":"https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb","mode":"browser","format":"text","waitMs":1500,"timeoutMs":20000,"maxChars":6000,"maxItems":20}
```

Complete native response:

```json
{"ok":false,"url":"https://www.xiaohongshu.com/404?source=/404/sec_vumwhiUr?redirectPath=https%3A%2F%2Fwww.xiaohongshu.com%2Fexplore%2F65cacd80000000002c02a4bb&error_code=300031&error_msg=%E5%BD%93%E5%89%8D%E7%AC%94%E8%AE%B0%E6%9A%82%E6%97%B6%E6%97%A0%E6%B3%95%E6%B5%8F%E8%A7%88&uuid=2ad5bc1c-f789-4cb3-8940-74acf3a84f20&verifyMsg=","status":200,"mode":"browser","format":"text","contentType":"text/html; charset=utf-8","title":"小红书 - 你访问的页面不见了","platform":{"name":"xiaohongshu","state":"unavailable","reason":"Xiaohongshu returned business error 300031 without the target note. This response does not establish that the note was deleted or that its body was parsed."},"error":{"code":"PLATFORM_UNAVAILABLE","message":"Xiaohongshu returned business error 300031 without the target note. This response does not establish that the note was deleted or that its body was parsed."},"data":{},"matchedCount":0,"truncated":false}
```

No target note body was returned. HTTP 200 does not change the failed result, and the business error does not prove deletion. The adapter now explains this concrete blocker and keeps `data` empty. A complete public share URL may be supplied unchanged by its owner in a later authorized test; the offline query-preservation regression does not demonstrate live access and does not generate a token.

### Local release checks

The declared `test`, `check` and `release:prepare` scripts were executed through the available bundled pnpm runner. The Python suite ran 75 tests: 74 passed and the opt-in browser-fixture test was skipped. Node syntax checks and the static manifest checks passed. The archive verifier checked all 19 allowlisted entries against source bytes and `SHA256SUMS`. These local checks are separate from the two native outcomes above.

## Result model and interpretation

- Article/post/video descriptions and product fields are parsed from the response DOM, recognized embedded JSON, and matching JSON-LD only. No page script is evaluated and no secondary request is made.
- Product success requires a title attributed to product DOM, JD mobile state for the requested matching SKU, or matching JSON-LD, plus a numeric real price or attributable details. Login-required or masked prices are reported as such, never fabricated.
- Platform `state: "content"` is the sole content-success state. `metadata_only`, `login_required`, `challenge`, `access_denied`, `unavailable`, `shell_only` and `empty` are not content success. Network timeout/fetch failure can have no status or platform state.
- Offline tests validate parser behavior and regression safety; they do not demonstrate a public platform response.
