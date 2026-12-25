# 平台验证记录

本记录区分离线夹具覆盖与真实原生 DSH 工具结果。单独的状态码不算内容成功：只有 `ok: true`、`platform.state: "content"`，并且有实际目标正文/说明，或有可归属商品标题及价格/详情，才算成功。结果只描述所列 URL、参数和时间，不承诺未来或一般性的网站访问。

## 先前基线（2026-12-07，Asia/Shanghai）

以下是 0.2.0 包验证前通过 DSH 直接调用 `scrapling_fetch` 得到的结果。`format` 为 `text`，`timeoutMs` 为 20000，未另行说明时 `maxItems` 使用默认值 50。这些是历史证据，不是未来运行的结果。

| 平台 / 精确目标 | 模式与 maxChars | 先前原生结果 | 证据 / 限制 |
| --- | --- | --- | --- |
| [微信文章](https://mp.weixin.qq.com/s/Ilokx5VNSYjgnf2TqBh2MA) | `http`，8000 | HTTP 200，`ok: true`，`content` | 文章标题“欢迎来到科技老王TechD”，作者王浩辰，账号科技老王TechD，正文和两个图片 URL；`source: wechat-dom`。 |
| [微博详情](https://weibo.com/2/detail/5371997196650589) | `http`，6000 | HTTP 200，`ok: true`，`content` | 目标帖子 ID 匹配；作者数字中国建设峰会和帖子正文；`source: weibo-dom`。 |
| [知乎回答](https://www.zhihu.com/question/550824549/answer/2655856733) | `browser`，`waitMs: 1500`，6000 | HTTP 200，`ok: true`，`content` | 目标回答 ID 2655856733，回答作者桔了个仔和实际回答正文；`source: zhihu-state`。 |
| [小红书笔记](https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb) | `http`，6000 | HTTP 200，`ok: false`，`unavailable` | 最终 URL 为站点 `/404`；业务错误码 300031；没有目标内容。仅凭此响应不能断定笔记已删除。 |
| [抖音视频页面](https://www.douyin.com/video/7650540226531717595) | `http`，6000 | HTTP 200，`ok: false`，`shell_only` | 只有应用壳和目标 ID，没有视频说明。浏览器模式下另一个[分享页面](https://www.iesdouyin.com/share/video/7650540226531717595/)使用 `waitMs: 1500` 超时，没有 HTTP 状态或最终 URL。 |
| [淘宝商品](https://item.taobao.com/item.htm?id=637859069133) | `http`，6000 | HTTP 200，`ok: false`，`login_required` | 返回页面含明确的 `window._config_` 登录动作；浏览器基线也重定向到登录页。没有商品标题、价格或详情。 |
| [京东商品](https://item.jd.com/100230169043.html) | `http` 和 `browser`，6000 | HTTP 200，`ok: false`；`shell_only` / `login_required` | HTTP 只返回壳和商品 ID；浏览器最终到达 `passport.jd.com/new/login.aspx`。没有实际商品内容。 |

## 0.2.0 原生 DSH 结果（2026-12-10，Asia/Shanghai）

已安装的包报告版本为 `0.2.0`；插件行已启用且处于活动状态。直接调用 `scrapling_health` 返回以下失败。七次原生 `scrapling_fetch` 调用也在产生响应前返回同一失败：

```json
{"ok":false,"error":{"code":"WORKER_FAILED","message":"Scrapling worker exited with code 2.","hint":"Run scrapling_health and check Python dependencies."}}
```

以下记录所有明确提供的参数。没有调用提供 headers、credentials、proxy、selector 或 TLS 覆盖；`maxItems` 使用配置默认值 50。当时无法确认当前 Host 模块是否是新加载的，因此这些失败不能证明全新的 0.2.0 运行时行为。

| 平台 / 精确目标 | `scrapling_fetch` 精确参数 | 原生结果 |
| --- | --- | --- |
| 微信 | `{"url":"https://mp.weixin.qq.com/s/Ilokx5VNSYjgnf2TqBh2MA","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 微博 | `{"url":"https://weibo.com/2/detail/5371997196650589","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 知乎 | `{"url":"https://www.zhihu.com/question/550824549/answer/2655856733","mode":"browser","waitMs":1500,"format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 小红书 | `{"url":"https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 抖音 | `{"url":"https://www.douyin.com/video/7650540226531717595","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 淘宝 | `{"url":"https://item.taobao.com/item.htm?id=637859069133","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |
| 京东 | `{"url":"https://item.jd.com/100230169043.html","mode":"http","format":"text","maxChars":6000,"timeoutMs":20000}` | `ok: false`，`WORKER_FAILED`，退出码 2 |

七次调用都没有 HTTP 状态、最终 URL、`platform.state` 或内容字段。这里不宣称新的平台内容成功，也不据此判断网站当前的访问策略或可用性。上面的历史行仍然只是历史记录。

另一个全新的 Node 进程使用配置的本地解释器和浏览器目录导入了已安装的入口。其 worker 健康检查返回 `ok: true`、Python `3.12.14`、Scrapling `0.5.2` 和 `browserAvailable: true`。这是独立诊断，不是原生 DSH 工具成功，也不是平台内容测试。它提示 Host 模块与运行时可能不一致；较早安装留下缓存 worker 路径只是推测，并未确认原因。

已安装的 DSH 文档说明，替换已加载包需要重启才能加载新的 JavaScript 模块。上述失败发生时，全新的 0.2.0 原生验证因等待重启而受阻。之后的重启和下面的定向观察已经取代该等待状态。不得尝试登录、破解 CAPTCHA、绕过签名或绕过浏览器拒绝。

## 之后的 0.2.0 重启与定向诊断（2026-12-10，Asia/Shanghai）

用户确认重启 DSH 后，原生健康检查通过，七次直接原生抓取都得到了响应。微信、微博和知乎返回可归属的目标内容；小红书仍为 `unavailable`，业务错误码 300031；抖音 HTTP 模式为 `shell_only`；淘宝需要登录；京东返回壳。这些是之后的观察，不是 0.2.1 的重跑。

随后对原始抖音目标进行的一次原生浏览器调用返回 HTTP 200 和 `metadata_only`（版本 0.2.0）。明确的 HTML/XPath 诊断找到一个含实际视频说明的 `h1`，以及指向目标 `7650540226531717595` 的 canonical URL；流式 `aweme` 值为空。这个观察表明，问题是没有覆盖渲染 DOM 分支，而不是脚本扫描上限。诊断调用如下：

```json
{"url":"https://www.douyin.com/video/7650540226531717595","mode":"browser","format":"html","xpath":"//h1 | //script[@type='application/ld+json' and not(contains(.,'BreadcrumbList'))]","maxChars":18000,"maxItems":20,"timeoutMs":20000,"waitMs":1500}
```

返回的说明为“科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网”。所选响应的 `matchedCount: 1` 且 `truncated: false`。这是原生 DOM 诊断证据；当时还不是更新后适配器结构化的内容成功结果。小红书浏览器模式仍返回 `/404?…error_code=300031`，没有目标笔记正文，`ok: false`。

## 0.2.1 定向验证（2026-12-10，Asia/Shanghai）

该修复要求 canonical/OG 目标身份匹配、唯一的 `h1`，并要求说明/标题一致后才接受抖音 DOM 文本。嵌入状态优先；HTTP 拒绝、登录、挑战和不可用状态仍会清空内容。小红书 300031 仍是不可用结果，并明确不据此判断笔记已删除。

0.2.1 包已通过 `plugin_manager` 安装。成功响应报告 `changed: true`、`application: "applied"`、`version: "0.2.1"` 和 `warnings: []`；包管理器日志另外报告弃用的传递依赖和 peer-dependency 警告。一次早期安装调用由于传入空 registry 而在未改变任何内容前失败；修正调用使用了有效的 HTTPS registry。该成功响应没有要求重启。下面两次直接调用展示了更新后的 Python 提取分支；不声称新的 JavaScript 模块生成已加载。

以下是这次 0.2.1 定向验证仅有的两个公开平台调用。没有提供 headers、credentials、proxy、selector、TLS 覆盖、次级 API 请求或页面脚本执行。下面记录两次工具的完整返回；两次 `truncated` 都为 false。其余五个平台没有为该补丁版本重跑。

### 抖音：取得目标说明

精确的原生 `scrapling_fetch` 参数：

```json
{"url":"https://www.douyin.com/video/7650540226531717595","mode":"browser","format":"text","waitMs":1500,"timeoutMs":20000,"maxChars":6000,"maxItems":20}
```

完整原生响应：

```json
{"ok":true,"url":"https://www.douyin.com/video/7650540226531717595","status":200,"mode":"browser","format":"text","contentType":"text/html","title":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网 - 抖音","platform":{"name":"douyin","state":"content","reason":""},"data":{"kind":"video","id":"7650540226531717595","text":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网","source":"douyin-dom","description":"科学家都不敢相信的冷知识合集——比科幻电影还离谱，但编剧都不 #知识分享 #涨知识 #冷知识科普 #火遍全网 - 二哈和他的白猫师尊于20260613发布在抖音，已经收获了5585个喜欢，来抖音，记录美好生活！"},"matchedCount":1,"truncated":false}
```

这满足该 URL 和调用的目标内容标准：`ok: true`、`platform.state: "content"`、视频 ID 匹配，并且 `data.text` 中有来自 `douyin-dom` 的实际说明。`description` 是附加元数据，不是成功判定依据。

### 小红书：上游 300031 仍未解决

精确的原生 `scrapling_fetch` 参数：

```json
{"url":"https://www.xiaohongshu.com/explore/65cacd80000000002c02a4bb","mode":"browser","format":"text","waitMs":1500,"timeoutMs":20000,"maxChars":6000,"maxItems":20}
```

完整原生响应：

```json
{"ok":false,"url":"https://www.xiaohongshu.com/404?source=/404/sec_vumwhiUr?redirectPath=https%3A%2F%2Fwww.xiaohongshu.com%2Fexplore%2F65cacd80000000002c02a4bb&error_code=300031&error_msg=%E5%BD%93%E5%89%8D%E7%AC%94%E8%AE%B0%E6%9A%82%E6%97%B6%E6%97%A0%E6%B3%95%E6%B5%8F%E8%A7%88&uuid=2ad5bc1c-f789-4cb3-8940-74acf3a84f20&verifyMsg=","status":200,"mode":"browser","format":"text","contentType":"text/html; charset=utf-8","title":"小红书 - 你访问的页面不见了","platform":{"name":"xiaohongshu","state":"unavailable","reason":"Xiaohongshu returned business error 300031 without the target note. This response does not establish that the note was deleted or that its body was parsed."},"error":{"code":"PLATFORM_UNAVAILABLE","message":"Xiaohongshu returned business error 300031 without the target note. This response does not establish that the note was deleted or that its body was parsed."},"data":{},"matchedCount":0,"truncated":false}
```

没有返回目标笔记正文。HTTP 200 不会改变失败结果，业务错误也不能证明笔记已删除。适配器现在说明了这一具体阻碍并保持 `data` 为空。笔记所有者以后可在得到授权时原样提供完整公开分享 URL；离线查询参数保留回归不代表实时访问，也不会生成令牌。

### 本地发布检查

已通过可用的内置 pnpm runner 执行声明的 `test`、`check` 和 `release:prepare` 脚本。Python 套件运行 75 项：74 项通过，选择性浏览器夹具跳过。Node 语法检查和静态 manifest 检查通过。归档检查器将全部 19 个白名单条目与源字节及 `SHA256SUMS` 逐项核对。这些本地检查与上面两个原生结果相互独立。

## 0.3.0 本地验证（2026-12-13，Asia/Shanghai）

使用插件配置的 Windows x64 Python 3.12.14 和 Scrapling 0.5.2 运行 `test`。Node 入口的 UTF-8 协议、超时、取消、并发和卸载回归均通过。Python 各次测试结果如下。

| 环境 | 通过 | 跳过 | 失败 |
| --- | ---: | ---: | ---: |
| 默认环境 | 105 | 3（浏览器、Pillow 解码和真实 OCR） | 0 |
| 通过局部 `PYTHONPATH` 加载已校验的可选依赖，设置 `SCRAPLING_TEST_OCR=1` | 107 | 1（浏览器） | 0 |

第二组使用 RapidOCR 1.4.4、ONNX Runtime 1.23.2、Pillow 12.2.0 和 NumPy 2.2.6。超限图片曾影响同一进程的后续绘字。修复后按图检查像素数，并验证通过和拒绝两条路径都保持 Pillow 原有像素限制。测试只在运行时加载工作区依赖，未将这些依赖写入插件使用的虚拟环境。

双语夹具使用合成作品数据和 920 × 270 的 PNG，在本地替代网络下载，实际执行作品匹配、图片校验、模型推理及落盘。保存的 19077 字节与输入一致，SHA-256 为 `9a913568c917035a4e0b7246e970f1debaaf9f90d49110a3e1f65556e31683ea`。清单记录 `pipelineState: completed`、`ok: true`、`truncated: false`。识别结果为“本地文字识别”（0.9999）和“LOCAL OCR 123”（0.9966），每行都有四点框，并与文本文件一致。这些置信度只描述该样本的模型输出。

本次未在 DSH 安装 0.3.0。现有原生 `scrapling_health` 以 `{}` 调用，返回 `ok: true`、Python 3.12.14、Scrapling 0.5.2、`browserAvailable: true`，缺少新版的 `ocr` 与 `browserLaunchTested` 字段。工具列表中没有 `scrapling_douyin_images`。本地 Patchright 探测在创建 Windows 命名管道时遇到 `PermissionError: [WinError 5]`，未验证浏览器启动。没有用本版原生工具请求公开作品，未验证线上图片下载、七平台内容、图标、详情、主题或两种语言环境的实际显示。

## 0.5.4 原生 DSH 结果（2026-12-21，Asia/Shanghai）

安装用 `plugin_manager install_bundle` 指向 `dist/local-scrapling-dsh-0.5.4.tgz`，返回 `application: applied`、`version: 0.5.4`、`warnings: []`。

| 查询 | 参数 | 结果 |
| --- | --- | --- |
| 专业目录·计算机技术 | `kind=catalog`、`mode=browser`、`waitMs=3000`、`maxItems=15`、`maxChars=7000` | `ok: true`、`status: 200`、`matchedCount: 1`、`extract: {state: cards, candidates: 1, matched: 1}` |
| 专业目录·计算机科学与技术 | 同上 | `ok: true`、`matchedCount: 2`、`extract: {state: cards, candidates: 2, matched: 2}` |

- 计算机技术：`year 2027`、`085404`、专业学位、专业学位类别 `0854` 电子信息，`category` 为空，符合专业学位卡片只列类别的公开结构。
- 计算机科学与技术：`077500`（学术学位、理学、一级学科 0775）与 `081200`（学术学位、工学、一级学科 0812），`year` 均为 2027。
- 这两次查询在此前版本都返回 `NO_MATCH`。根因是页脚备案号“京公网安备11010202009747号”中的 14 位数字被身份守卫误判，导致结果行被整体丢弃；修复见[0.5.4 说明](release-notes-0.5.4.md)。
- 每次只提交一次搜索，未出现登录、验证、联想项点击或多页抓取；结果仅为研招网公开专业目录条目，不含考生信息。



- 普通 `scrapling_fetch` 对受支持平台的无选择器文本或 Markdown 请求分析已返回的 DOM 与嵌入 JSON。目标正文或说明须能归属到请求的文章、帖子或作品。显式选择器和 HTML 使用通用 `items` 输出，JSON 模式解析响应正文。

- `scrapling_douyin_images` 的 `urlSource: "original"` 表示图集或封面对象提供了明确的原图/下载字段；`urlSource: "page_image"` 表示所选的是目标作品对象内的页面图片地址。二者均须先通过 HTTPS 图像域、DNS 公网地址及下载校验；通用 `og:image` 和任意 DOM 图片不会用作作品图。
- 商品成功要求商品 DOM 标题、与请求 SKU 匹配的京东移动状态或匹配的 JSON-LD，并且有真实数字价格或可归属详情。登录要求或被遮蔽的价格会如实报告，不会编造。
- `platform.state: "content"` 是唯一的内容成功状态。`metadata_only`、`login_required`、`challenge`、`access_denied`、`unavailable`、`shell_only` 和 `empty` 都不算内容成功。网络超时或抓取失败可能没有状态或平台状态。
- 对图片工具，`platform.state: "content"` 只说明页面中找到了匹配作品的图项。完整处理还要求 `ok: true` 和 `pipelineState: "completed"`。检查逐图 `urlSource`、`filePath`、`sha256` 和 `ocr.state` 能区分来源、下载与识别结果。`no_text` 表示该图未检出文字。
- 离线测试验证解析器行为和回归安全，不证明公开平台响应。

## 0.5.5 验证记录（2026-12-25，Asia/Shanghai）

- 环境：Python 3.12.14、Scrapling 0.5.4（本地插件虚拟环境与官方 MCP 虚拟环境版本一致）、markdownify 1.2.4、curl_cffi 0.17.1、patchright 1.64.4、pypdfium2 5.15.2、rapidocr-onnxruntime 1.4.4、onnxruntime 1.23.2。
- 回归：`node test_index.mjs` 通过；Python 146 项测试通过（2 项按环境变量跳过）。
- 兼容性：升级前在临时虚拟环境运行同一测试套件，除版本号硬编码断言外全部通过；正式环境升级后版本断言同步更新并通过。
- 重试：`Fetcher.get` 抓取 `https://example.com/` 每档 6 次，`retries=0` 2/6、`retries=1` 4/6、`retries=3` 6/6；失败均为 `curl: (35)/(56) Recv failure: Connection was reset`。真实站点（北京大学招生网、清华大学官网）各 3/3 成功。
- 说明：本记录为离线回归与网络实测，不代表所有平台内容已验证；抖音图集实测仍受页面是否公开返回目标作品字段限制。
