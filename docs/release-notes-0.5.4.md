# 0.5.4 本机补丁说明（2026-12-21，Asia/Shanghai）

## 现象

研招网全国专业目录查询“计算机技术”时，页面已经渲染出结果卡片，`nationalSearch.extract.state` 为 `cards`、`candidates` 为 1，但 `matched` 为 0，工具返回 `NO_MATCH`。0.5.2 修正专业学位卡片字段、0.5.3 兼容类别冒号后，该现象没有变化。

## 根因

结果行的隐私守卫把官网页脚误判为个人身份信息：

- 研招网每页页脚都有“京ICP备19004913号-1 京公网安备11010202009747号”。
- 备案号 `11010202009747` 是连续 14 位数字，命中 `admissions_extract.py` 中 `IDENTITY` 的 13 位以上数字规则。
- `national_rows` 在命中后直接返回空列表，于是卡片解析正确也无法产出结果行。

页脚是官方网站公开的登记号，出现在结果行附近是正常页面结构，不属于考生个人身份信息，也不应触发隐私保护丢弃。

## 修复

- `admissions_extract.py` 的身份规则把紧跟在“备”字之后的长数字排除，不再匹配备案号；其余 13 位以上数字（身份证号、考生编号等）仍按原规则拦截。
- 新增回归：带备案号的完整结果页仍解析出精确匹配；带“身份证号 110101199003071234”的页面仍被拦截并留空。

## 离线取证

- 保存官方渲染页面到 `dist/diag-053-page.html`，离线调用仓库解析函数：`search-result` 计数为 1，`zy-item` 计数为 1，`result_state` 为 `cards`，`national_cards` 为 1 行（`085404`、专业学位、类别 `0854` 电子信息）。
- 修复前 `national_rows` 返回 0 行；命中片段为 `11010202009747`，上下文为页脚“京公网安备…号 官方微信”。
- 修复后同一页面返回 1 行；`京公网安备11010202009747号` 不再命中，`身份证号 110101199003071234`、`考生编号 1234567890123` 仍命中。

## 本机验证命令

```
node --check index.js && node --check test_index.mjs && node --check scripts/release.mjs
python -B -m unittest test_admissions
```

`test_admissions` 共 38 项，包含新增的页脚备案号回归，全部通过。

## 本机工具实测（0.5.4 已安装）

安装：`plugin_manager install_bundle` 指向 `dist/local-scrapling-dsh-0.5.4.tgz`，结果为 `application: applied`、`version: 0.5.4`、`warnings: []`、`changed: true`。

查询一（专业学位）：`scrapling_admissions`，`url=https://yz.chsi.com.cn/zsml/`、`kind=catalog`、`major=计算机技术`、`mode=browser`、`waitMs=3000`、`maxItems=15`、`maxChars=7000`。结果 `ok: true`、`status: 200`、`matchedCount: 1`、`nationalSearch.stage: matched`、`extract: {state: cards, candidates: 1, matched: 1}`；条目为 `year 2027`、`majorCode 085404`、`major 计算机技术`、`degreeType 专业学位`、`disciplineType 专业学位类别`、`disciplineCode 0854`、`discipline 电子信息`，`categoryCode`/`category` 为空，与专业学位卡片只列类别的官方结构一致。

查询二（学术学位，同一次修复前的失败查询）：`major=计算机科学与技术`，其余参数相同。结果 `ok: true`、`matchedCount: 2`、`nationalSearch.stage: matched`、`extract: {state: cards, candidates: 2, matched: 2}`；条目为 `077500 计算机科学与技术 学术学位 理学 一级学科 0775` 与 `081200 计算机科学与技术 学术学位 工学 一级学科 0812`，`year` 均为 2027。

结论：此前“计算机科学与技术”的 `NO_MATCH` 与“计算机技术”的空结果同源，都是页脚备案号触发身份守卫，不是官网没有该类目。两次查询都只提交一次搜索，未出现登录、验证或多页抓取。

## 未验证或仍需人工确认

- 真实服务端的搜索结果、分页与登录限制仍以官网为准；工具只提交一次搜索，遇验证或拒绝即停止。
- 其它高校页面的页脚写法如与研招网不同，需要按同样方式补实测记录，不得据此推断该高校结果可用。
