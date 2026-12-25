# Scrapling DSH 0.4.1 本机补丁

## 公开专业目录

清华大学的院系目录含有复试线提示，旧版在自动判断时可能把专业目录当成复试线，导致切换院系后查不到专业。本版先识别名单并限制输出字段，再结合院系、标题与表头判断类型。院系切换仍需在目标正文中核对。无法确认时返回 `DEPARTMENT_MISMATCH`。

可以在[清华大学公开目录](https://yzbm.tsinghua.edu.cn/publish/s02/s0203/detail/1d58a1e4-dc87-49f9-be0a-d000c060763f?yxsdm=599)用 `mode=browser`、`kind=auto`、`department=024`、`major=085400` 和 `direction=计算机科学与技术` 检索。核对结果中的 `department`、招生年度、专业代码、方向和考试科目，避免使用原院系的内容。

## 可选筛选字段

调用 `scrapling_admissions` 时只要求提供 `url`。如果客户端要求填写所有参数，未使用的 `department`、`major`、`direction` 和 `keyword` 可分别填 `"*"`。`year=0` 表示不限年份，`plan=all` 表示不限计划。查询具体年份时可用 2000 到 2099 的整数。星号不匹配字符串片段，“不限”仍作为正文关键词处理。

查询历年复试线时可用 `kind=cutoffs`、`major=081200`、`plan=regular` 和 `year=0`。查询简章则用 `kind=brochure` 并给出 `keyword`。工具仍会拒绝把不同类型的专用条件混用。

## 结果核对

- [上一版插件入口联测](release-notes-0.4.0.md)保留了公开来源、附件摘要和脱敏成绩。当前版本的本机安装与原生工具实测另行记录。
- `matchedCount` 表示读取范围内的匹配数。`nextOffset` 表示可继续分页。请同时检查 `sources`、`truncated` 和 `warnings`，并区分初试原始分、折合分及复试线。
- 公开动态目录需要页面支持直接选择院系。遇到登录、验证或访问受限即停止。PDF 需要可提取的文字层。名单只给出脱敏成绩、可确认的专业代码和来源位置。

本版仅在本机更新，未对外发布。
