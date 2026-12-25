# 0.5.5 本机补丁说明

本版不新增工具，做两件事：版本收敛与 HTTP 抓取抗抖动。

## 版本收敛到 Scrapling 0.5.4

- `requirements.txt` 由 `scrapling[fetchers]==0.5.2` 改为 `scrapling[fetchers]==0.5.4`，与官方 MCP 的虚拟环境版本一致；`markdownify==1.2.4` 不变。
- `test_worker.py` 的版本断言与 `index.js`、`worker.py` 的版本说明同步更新。
- 兼容性先行验证：在临时虚拟环境安装 0.5.4 运行全部 Python 测试，除版本号硬编码断言外无失败；正式环境升级后全量测试通过。

## HTTP 抓取重试

- 现象：本机出口访问部分域名时偶发 `curl: (35)` / `curl: (56) Recv failure: Connection was reset`，0.5.2 与 0.5.4 按相同比例出现，属本机网络干扰，不是版本退化。旧实现 `retries=1` 仅尝试一次。
- 修复：`scrapling_fetch` 的 `http` 模式改为 `retries=3`、`retry_delay=1`，单次超时按 `timeoutMs / 3` 计算（下限 0.5 秒），使重试总耗时仍落在一次调用预算内；`browser` 与 `stealth` 不使用该重试。
- 实测（0.5.2 直连 `Fetcher.get` 抓 `https://example.com/`，每档 6 次）：`retries=0` 成功 2/6，`retries=1` 成功 4/6，`retries=3` 成功 6/6（含 1 秒间隔，合计约 18.6 秒）。
- 提示：`timeoutMs` 配置仍默认 30000；并发访问高校站点时可在运行时覆盖层调高（本机覆盖层已设 90000）。

## 限制

- 不绕过登录、验证码、签名或访问拒绝；重试只针对连接/传输错误。
- 抖音图集仍取决于页面是否公开返回可归属目标作品的原图字段，验证记录见[平台验证记录](platform-verification.md)。
