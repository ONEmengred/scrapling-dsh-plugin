# 发布流程

本流程仅适用于 `@local/scrapling-dsh`，且仅发布到 `https://github.com/ONEmengred/scrapling-dsh-plugin`。它与父工作区中的其他项目隔离。不得将父工作区整体暂存，不得使用历史泄露的 token、索取或打印凭据、强制推送、覆盖既有版本或标签，也不得发布到 npm。

## 本地准备

1. 使用隔离的仓库副本，核实分支、工作区、标签，并确认 `origin` 精确指向指定 Scrapling 仓库。只纳入 Scrapling 发布文件。
2. 按 SemVer 更新 `package.json`，同步更新日志、验证记录和 `docs/release-notes-<version>.md`，然后审阅完整差异。
3. 让 `python` 指向配置的解释器，通过包管理器依次执行 `package.json` 声明的 `test`、`check` 和 `release:prepare` 脚本，例如 `pnpm run test`、`pnpm run check` 和 `pnpm run release:prepare`。本地使用的解释器选择脚本不随包分发。可用 `SCRAPLING_TEST_BROWSERS=1` 启用本地 Chromium 夹具。实际 OCR 验证需加载可选依赖并设 `SCRAPLING_TEST_OCR=1`。本地夹具不能证明平台可访问。
4. `release:prepare` 依据 `package.json` 精确白名单生成归档。检查 `.tgz` 成员、包内版本、Host 入口、Python 模块、patch、locale、图标、文档和测试；用归档检查器逐字节比对源文件并校验 `SHA256SUMS`。包内不得包含工作区规则、VCS 文件、凭据、缓存、日志、转录、环境文件、虚拟环境或无关文件。
5. 审核后将归档和校验文件保留在本地 `dist/`，仅上传明确指定的版本产物。

## 本地检查通过后发布

1. 再次确认当前分支为 `main`，远端 URL 完全匹配指定仓库，并确认 `v<version>` 标签在本地和远端都不存在。若已存在则停止，不移动或覆盖标签。
2. 仅提交审查过的 Scrapling 源码与文档，推送提交；在同一提交创建 `v<version>` 标签并推送。不得强推。
3. 为该标签创建正式 GitHub Release，上传 `.tgz` 和 `SHA256SUMS`。仅使用现有安全 Git/GitHub 凭据管理。若权限或认证条件不足，停在本地准备阶段并准确说明缺少的条件。

## 远端核验

确认远端 `main` 提交与标签指向本地发布提交；确认 Release 已正式发布且不是草稿或预发布；下载两个附件；比较归档 SHA-256、包内版本和必要文件，并核实下载归档与本地构建一致。记录提交、标签、Release URL、资产文件名和校验值。仅有本地 tarball 或已排队的上传不能算发布完成。
