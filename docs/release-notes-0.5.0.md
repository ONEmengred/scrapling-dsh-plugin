# Scrapling 0.5.0 本机更新说明

## 研招网全国专业目录

在[研招网](https://yz.chsi.com.cn/zsml/)使用 `scrapling_admissions`，设置 `kind=catalog`、`mode=browser`，填写 `major` 专业全名。独立浏览器只点击一次可见的搜索按钮，不保存登录状态。院系与方向请在高校目录中查询。

只有提交后新增且专业精确匹配的表格行，并且能确认招生单位名称或单位数量时，工具才返回相应记录。`institutionCount` 指招生单位数量，招生人数须查各校招生计划。查询不自动翻页。联想词、原有表格或单独的页面标题不计入结果。

`nationalSearch.stage` 表示最后一次操作。`opening` 为打开入口，`before_fill` 为检查表单，`filled` 为已填写，`click_started` 为已开始点击，`clicked` 为点击完成，`matched` 为已核实新结果。遇到 `LOGIN_REQUIRED`、`ACCESS_CHALLENGE` 或 `SEARCH_REJECTED` 请本人在官网核查。请勿提供密码、验证码或会话数据。

## 本地识别扫描页

在插件配置指向的 Python 中安装 `requirements-ocr.txt` 所列依赖。使用 `scrapling_health` 核对 `admissions.pdfOcr.available`。实际识别以具体材料的 `sources[].pdf.ocrPages` 和带 `location.method=ocr` 的匹配行为准。

- 默认 `auto` 用于含图像且文字层不足 24 个字符的页面。`off` 仅读文字层。`force` 仅使用渲染后的图像识别。
- `maxOcrPages` 默认 6，最多 12。设为 0 时不能指定 `force`。多份附件共用页数、同一个模型和 `timeoutMs`，总时限最多 120 秒。
- 单个响应上限 12 MiB，每份 PDF 最多检查前 60 页。请核对 `textPages`、`ocrPages`、`skippedPages`、`warnings` 和 `truncated`。OCR 的行序或列对应可能有误，关键数字应对照原表。

## 已核对的材料

使用[广东财经大学 2026 年 MBA 招生简章](https://mba.gdufe.edu.cn/2026/0304/c10666a233633/page.htm)中嵌入的[八页 PDF](https://mba.gdufe.edu.cn/_upload/article/files/10/f3/b6002d7e4a74b070749185b616c8/dba7e8bc-89bc-47d4-83c6-0e31209a76ed.pdf)。原件有文字层，SHA-256 为 `faf9a9daf6a6911923c552f2ad14b55af48efca45c33ace5b97618cfd8e883b2`。

本机分别读取原件文字层、强制识别原件八页，并将原件第 1 和第 7 页转成无文字层的双页测试副本进行自动识别。三次均可核对第 7 页的两项学费。非全日制 MBA 三年共 16.8 万元，全日制 MBA 两年共 5.6 万元。测试副本仅用于验证自动识别路径，原件和副本均不打包。此项验证不涵盖任意原生扫描件的版式或识别精度。
