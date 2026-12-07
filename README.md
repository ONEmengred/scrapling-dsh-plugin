# Scrapling for DeepSeek Harness

这是一个 DSH Host bundle。安装后先调用 `scrapling_health` 检查环境，再调用 `scrapling_fetch` 抓取页面。Python Worker 独立于 DSH Node Host；Scrapling 不会安装进 DSH 自身 Python 环境。

## 功能与限制

- `http` 使用 Scrapling `Fetcher`；`browser` 与 `stealth` 是两个等价别名，均由 Scrapling 0.5.2 的 `StealthyFetcher` 渲染 JavaScript，不会求解 Cloudflare 挑战。
- 使用 CSS 或 XPath 选择器，支持文本、属性、原始/选中 HTML、Markdown 和 JSON；支持自定义请求头、代理、TLS 校验、超时和输出上限。
- 返回最终 URL、HTTP 状态码、页面标题、匹配数和截断状态；HTTP 错误也会尽可能保留响应内容。
- 只支持 HTTP/HTTPS GET。不会运行调用方提供的脚本、保持会话、提交表单、绕过认证或访问控制。请遵守网站条款和 robots 规则。

## 安装 Python 依赖

需要 Python 3.10 或更新版本。以下 PowerShell 示例从克隆目录执行，并在其中创建隔离环境：

```powershell
Set-Location <path-to-cloned-repository>
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .equirements.txt
```

浏览器模式还需安装 Chromium：

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location) 'browser-cache'
.\.venv\Scripts\python.exe -m patchright install chromium
```

`requirements.txt` 固定直接依赖 `scrapling[fetchers]==0.5.2` 和 `markdownify==1.2.4`；pip 会解析传递依赖，文件不锁定完整的传递依赖图。`scrapling_health` 检查 Python 包、Scrapling fetcher 导入与 Chromium 文件路径；文件存在并不保证浏览器一定能启动。HTTP 模式无需 Chromium。

## 安装到 DSH

使用 **Plugins → Add plugin** 选择本地克隆目录，或在有 `plugin_manager` 的 DSH 会话中安装这个目录。Bundle 默认配置位于 `cordis.patch.yml`：

```yaml
pythonExecutable: python
tempDirectory: ''
browserDirectory: ''
timeoutMs: 30000
maxChars: 20000
maxItems: 50
```

将 `pythonExecutable` 设置为安装了 `requirements.txt` 依赖的 Python 解释器（建议填写绝对路径；Windows 示例：`<克隆目录>\\.venv\\Scripts\\python.exe`）；`tempDirectory` 可留空以使用系统默认临时目录，或改为可写目录。若浏览器模式使用独立缓存，请把 `browserDirectory` 设为上面安装 Chromium 的 `browser-cache` 绝对路径。配置字段可调默认超时（1000–120000 毫秒）、总提取字符数（100–200000）和条目数（1–200）。

## 调用示例

先检查环境：

```json
{"tool":"scrapling_health","arguments":{}}
```

抓取纯文本：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://raw.githubusercontent.com/D4Vinci/Scrapling/main/README.md","format":"text"}}
```

用 CSS 抽取标题、链接：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","css":"h1, a::attr(href)","maxItems":20,"maxChars":8000}}
```

用 XPath 抽取标题文本：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","xpath":"//h1//text()","format":"text"}}
```

将页面转为 Markdown：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","format":"markdown"}}
```

解析 JSON 响应（JSON 模式不可与 CSS/XPath/attribute 同时使用）：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://api.github.com/repos/D4Vinci/Scrapling","format":"json","maxChars":12000}}
```

渲染 JavaScript 页面（需要先安装 Chromium）：

```json
{"tool":"scrapling_fetch","arguments":{"url":"https://example.org/","mode":"browser","waitSelector":"h1","format":"markdown","timeoutMs":45000}}
```

`waitMs`、`waitSelector` 与 `networkIdle` 仅适用于 `browser`/`stealth` 模式；HTTP 模式提供这些参数会得到明确的输入错误。可在 DSH 工具调用界面选同名工具并填写 schema 参数；以上 JSON 展示的是工具名和参数形状，不是 CLI 命令。请求头和代理会出现在工具参数或会话历史中，请勿在其中放入秘密。

## 开发与测试

从插件目录运行本地 fixture 测试：

```powershell
Set-Location <path-to-cloned-repository>
.\.venv\Scripts\python.exe -B -m unittest -v test_worker.py
```

本地测试不访问公网。可通过 `SCRAPLING_TEST_BROWSERS=1` 启用 Chromium JavaScript 集成测试。该测试文件包含在包文件清单中。

## DSH 原生工具实测

2026-12-07，在已安装并启用的 `@local/scrapling-dsh` 中直接调用注册的 DSH 原生工具完成验证（不是直接运行 Worker）：

- `scrapling_health({})` 返回 `ok: true`，Python 3.12.14、Scrapling 0.5.2，并检测到配置缓存中的 Chromium 可执行文件。
- `scrapling_fetch({"url":"https://httpbin.org/html","format":"text"})` 返回 `ok: true`、HTTP 200、`text/html; charset=utf-8`，`truncated: false`；提取文本以 “Herman Melville - Moby-Dick” 开始。
- 同轮对 `https://example.org/` 的请求返回通用 `FETCH_FAILED`。可访问性取决于目标站点与当前网络/TLS/代理环境；遇到失败时检查这些设置或换一个允许访问的目标。
