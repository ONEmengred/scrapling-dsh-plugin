"""研招工具离线回归，所有姓名和编号均为虚构数据。"""
from __future__ import annotations

import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
import types
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import admissions as api
import admissions_deps as deps
import admissions_documents as docs
import admissions_extract as extract
import admissions_national as national
import worker

URL = 'https://grad.example.edu.cn/admissions/2026.html'
COURSES = '①101 思想政治理论 ②201 英语（一） ③301 数学（一） ④408 计算机学科专业基础'
CATALOG = f'''<title>2026年专业目录</title><h2>024 计算机学院</h2><table>
<tr><th>招生专业</th><th>研究方向</th><th>初试科目</th><th>复试科目</th></tr>
<tr><td rowspan="2">081200 计算机科学与技术</td><td>01 算法</td><td>{COURSES}</td><td>程序设计</td></tr>
<tr><td>02 自然语言处理</td><td>同上</td><td>同上</td></tr>
<tr><td>085400 电子信息</td><td>03 机器学习</td><td>同上</td><td>同上</td></tr></table>'''
SCORES = '''<title>计算机学院历年复试分数线</title>
<h2>2026年复试线</h2><p>专业 政治 外语 数学 专业课 总分</p>
<p>081200 计算机科学与技术 55 55 105 100 355</p>
<p>081200 计算机科学与技术（退役士兵） 45 45 85 90 310</p>
<h2>2025年复试线</h2><p>专业 政治 外语 业务课一 业务课二 总分</p>
<p>081200 计算机科学与技术 55 55 100 110 350</p>
<p>081200 计算机科学与技术 55 55 110 110 300</p>'''
BROCHURE = ('<title>2027年硕士研究生招生简章</title><article><p>一、招生计划</p>'
            '<p>2026年实际招生491人。2027年计划待下达。</p>'
            '<p>二、考试</p><p>考生应携带身份证和准考证参加考试。</p>'
            '<p>报名时请核对报考条件并检查所选的考试科目。</p>'
            + '<p>学制和学费依各专业的公开标准执行。报名成功后按规定日期打印相关材料。</p>' * 4
            + '<p>联系人 某人 12345678901</p></article>')


def lookup(raw, **options):
    data = raw.encode() if isinstance(raw, str) else raw
    with patch.object(api, 'get', return_value=(URL, data)):
        return worker.dispatch(dict(op='admissions', url=URL, **options))


def workbook():
    deps.load()
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = '不应返回的姓名'
    sheet.append(['2025年硕士拟录取名单'])
    sheet.append(['考生姓名', '考生编号', '专业代码', '初试成绩（折合百分制）', '复试成绩', '综合成绩', '备注'])
    sheet.append(['示例甲', '000000000000001', '081200', 69.67, 78.12, 73.05, '=1+1'])
    sheet.append(['示例乙', '000000000000002', '085400', 71, 88, 82])
    sheet.append(['示例丙', '000000000000003', '085400', None, None, 83])
    hidden = book.create_sheet('不可见')
    hidden.sheet_state = 'hidden'
    hidden.append(['不得读取'])
    book.create_sheet('独立表格').append(['示例丁', '000000000000004', '081200', 73, 87, 78])
    buf = BytesIO()
    book.save(buf)
    book.close()
    return buf.getvalue()


class Documents(unittest.TestCase):
    def test_load_verified_wheels(self):
        info = docs.health()
        self.assertTrue(info['available'])
        self.assertFalse(info['liveTested'])
        self.assertEqual((info['pdf'], info['xlsx'], info['xls']), ('7.3.1', '3.1.5', '2.0.2'))
        with patch.dict(deps.WHEELS, {next(iter(deps.WHEELS)): '0' * 64}):
            self.assertFalse(docs.health()['available'])
            self.assertRaises(ImportError, deps.verify, Path(__file__).resolve().parent / 'vendor')

    def test_xlsx_privacy_and_formula(self):
        data = workbook()
        kind, rows, cut = docs.parse(data)
        self.assertEqual(kind, 'xlsx')
        self.assertFalse(cut)
        self.assertNotIn('不得读取', str(rows))
        self.assertNotIn('=1+1', str(rows))
        result = lookup(data)
        self.assertEqual(result['matchedCount'], 2, result)
        self.assertEqual(result['sources'][0]['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(result['items'][0], dict(source=0, year=2025, location={'sheet': 1, 'row': 3}, majorCode='081200', initial=69.67, initialScale='折合分', retest=78.12, total=73.05))
        for secret in ('示例甲', '示例乙', '0000000000000', '不应返回的姓名'):
            self.assertNotIn(secret, str(result))
        self.assertEqual(lookup(data, kind='roster', major='085400')['matchedCount'], 1)
        for k in ('catalog', 'cutoffs', 'brochure'):
            self.assertFalse(lookup(data, kind=k)['ok'])

    def test_pdf_text_page_and_encryption(self):
        deps.load()
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
        writer = PdfWriter()
        page = writer.add_blank_page(width=420, height=420)
        buf = BytesIO()
        writer.write(buf)
        self.assertEqual(lookup(buf.getvalue())['error']['code'], 'NO_TEXT_LAYER')
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        stream = DecodedStreamObject()
        stream.set_data(b'BT /F1 12 Tf 30 300 Td (081200 55 55 105 100 355) Tj ET')
        page.replace_contents(stream)
        buf = BytesIO()
        writer.write(buf)
        kind, rows, cut = docs.parse(buf.getvalue())
        self.assertEqual((kind, rows, cut), ('pdf', [({'page': 1, 'line': 1}, ['081200 55 55 105 100 355'])], False))
        writer.encrypt('fixture')
        buf = BytesIO()
        writer.write(buf)
        self.assertEqual(lookup(buf.getvalue())['error']['code'], 'ENCRYPTED_DOCUMENT')

    def test_pdf_roster_requires_context(self):
        rows = [({'page': 1, 'line': i}, [line]) for i, line in enumerate(('2025年拟录取名单', '姓名 考生编号 初试成绩 复试成绩 总成绩', '示例甲 000000000000001 423 90.60 87.0'), 1)]
        record, = extract.extract_rows(rows, 'pdf', '', '', {'kind': 'auto'})[1]
        self.assertEqual(record, dict(year=2025, location={'page': 1, 'line': 3}, initial=423, retest=90.6, total=87))
        self.assertFalse(extract.extract_rows(rows[1:], 'pdf', '', '', {'kind': 'roster'})[1])

    def test_corrupt_macros_limits(self):
        for data in (b'%PDF-junk', b'PK\x03\x04junk', bytes.fromhex('d0cf11e0a1b11ae1')):
            self.assertEqual(lookup(data)['error']['code'], 'INVALID_DOCUMENT')
        buf = BytesIO()
        with ZipFile(buf, 'w') as archive:
            archive.writestr('xl/workbook.xml', '')
            archive.writestr('xl/vbaProject.bin', '')
        self.assertEqual(lookup(buf.getvalue())['error']['code'], 'UNSUPPORTED_DOCUMENT')
        with patch.object(docs, 'MAX_BYTES', 5):
            self.assertEqual(lookup(b'%PDF-123')['error']['code'], 'DOCUMENT_LIMIT')
        with patch.object(docs, 'MAX_ROWS', 3):
            self.assertTrue(lookup(workbook())['sources'][0]['truncated'])


class NationalSearch(unittest.TestCase):
    entry = 'https://yz.chsi.com.cn/zsml/'
    major = '计算机科学与技术'
    title = '<title>2026年全国硕士研究生招生专业目录</title>'
    table = ('<table><thead><tr><th>专业代码</th><th>专业名称</th><th>招生单位数</th></tr></thead>'
             '<tbody><tr><td>081200</td><td>计算机科学与技术</td><td>17所</td></tr></tbody></table>')

    card = ('<div class="search-result">搜索到 <b>1</b> 个相关专业</div>'
            '<div class="zy-list"><div class="zy-item"><div class="zy-info">'
            '<div class="zy-name">(081200) 计算机科学与技术 <div class="zy-tag zyxw">学术学位</div></div>'
            '<div class="zy-ml"><span>门类(08)工学</span><span>一级学科(0812)计算机科学与技术</span></div>'
            '</div><button class="zy-btn">开设招生单位</button></div></div>')

    profcard = ('<div class="search-result">搜索到 <b>1</b> 个相关专业</div>'
                '<div class="zy-list"><div class="zy-item"><div class="zy-info">'
                '<div class="zy-name">(085404) 计算机技术 <div class="zy-tag zyxw">专业学位</div></div>'
                '<div class="zy-ml"><span>专业学位类别(0854)电子信息</span></div>'
                '</div><button class="zy-btn">开设招生单位</button></div></div>')

    def test_static_assets_are_limited_to_official_resource_types(self):
        for host in ('t1', 't2', 't3'):
            for resource, ext in [('script', 'js'), ('stylesheet', 'css'), ('font', 'woff2')]:
                self.assertTrue(national.national_asset(f'https://{host}.chei.com.cn/a/site.{ext}?v=2', 'GET', resource, False))
        asset = 'https://t1.chei.com.cn/js/a.js'
        for address in (asset.replace('https:', 'http:'), asset.replace('t1.', 't4.'), asset.replace('/js/', '/a/../'),
                        asset.replace('/js/', '/%2f/'), asset.replace('.cn/', '.cn.example.org/'), asset + '.html'):
            self.assertFalse(national.national_asset(address, 'GET', 'script', False))
        for method, resource, navigate in [('POST', 'script', False), ('GET', 'script', True), ('GET', 'fetch', False), ('HEAD', 'font', False)]:
            self.assertFalse(national.national_asset(asset, method, resource, navigate))

    def test_fresh_classification_card_and_no_inferred_count(self):
        result, button = self.simulate('', ['', self.card])
        button.click.assert_called_once()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['nationalSearch']['stage'], 'matched')
        self.assertEqual(result['items'], [dict(source=0, location={'card': 1}, year=2026, majorCode='081200', major=self.major,
                                               degreeType='学术学位', categoryCode='08', category='工学', disciplineType='一级学科',
                                               disciplineCode='0812', discipline=self.major)])
        soup, title, _ = national.check_result_page(self.profcard)
        record, = national.national_rows(soup, title, {'major': '计算机技术'})
        self.assertEqual((record['degreeType'], record['categoryCode'], record['category']), ('专业学位', None, None))
        self.assertEqual((record['disciplineType'], record['disciplineCode'], record['discipline']), ('专业学位类别', '0854', '电子信息'))
        self.assertIsNone(record['year'])
        self.assertFalse(national.national_rows(soup, title, {'major': '计算机技术', 'year': 2026}))

    def test_footer_filing_number_is_not_mistaken_for_identity(self):
        filing = '<div>京ICP备19004913号-1 京公网安备11010202009747号</div>'
        soup, title, _ = national.check_result_page(self.title + self.card + filing)
        record, = national.national_rows(soup, title, {'major': self.major})
        self.assertEqual((record['majorCode'], record['year']), ('081200', 2026))
        personal = '<div>身份证号 110101199003071234</div>'
        soup, title, _ = national.check_result_page(self.title + self.card + personal)
        self.assertFalse(national.national_rows(soup, title, {'major': self.major}))

    def test_result_state_separates_empty_unrendered_and_cards(self):
        empty = ('<div class="search-result">搜索到 <b>0</b> 个相关专业</div>'
                 '<div class="no-data"><h3>搜索无结果</h3><p>请调整检索条件</p></div>')
        template = ('<div class="search-result">搜索到 <b>{{form.totalCount}}</b> 个相关专业</div>'
                    '<div class="zy-list"><div class="zy-item">{{item.zymc}}</div></div>')
        for raw, expected in (('<div class="search-box"></div>', 'absent'), ('<div class="zy-list"></div>', 'absent'),
                              (template, 'absent'), (empty, 'empty'), (self.card, 'cards'), (self.table, 'cards')):
            with self.subTest(expected=expected):
                self.assertEqual(national.result_state(national.check_result_page(raw)[0]), expected)

    def test_professional_card_needs_only_category_span(self):
        soup, title, _ = national.check_result_page(self.profcard)
        record, = national.national_rows(soup, title, {'major': '计算机技术'})
        self.assertEqual(record, dict(location={'card': 1}, year=None, majorCode='085404', major='计算机技术',
                                      degreeType='专业学位', categoryCode=None, category=None,
                                      disciplineType='专业学位类别', disciplineCode='0854', discipline='电子信息'))
        colon = self.profcard.replace('专业学位类别(0854)', '专业学位类别：(0854)')
        soup, title, _ = national.check_result_page(colon)
        self.assertEqual(national.national_rows(soup, title, {'major': '计算机技术'}), [record])
        for raw, needle in ((self.profcard.replace('专业学位类别(0854)电子信息',
                                                  '门类(08)工学</span><span>专业学位类别(0854)电子信息'), '计算机技术'),
                            (self.card.replace('<span>门类(08)工学</span>', ''), self.major),
                            (self.profcard.replace('(0854)电子', '(0855)电子'), '计算机技术'),
                            (self.profcard.replace('专业学位类别', '一级学科'), '计算机技术')):
            with self.subTest(raw=raw):
                soup, title, _ = national.check_result_page(raw)
                self.assertEqual(national.national_rows(soup, title, {'major': needle}), [])

    def test_empty_and_unconfirmed_results_get_distinct_errors(self):
        empty = ('<div class="search-result">搜索到 <b>0</b> 个相关专业</div>'
                 '<div class="no-data"><h3>搜索无结果</h3></div>')
        unrendered = '<div class="search-result">搜索到 <b>{{form.totalCount}}</b> 个相关专业</div>'
        for raw, code, state in ((empty, 'NO_RESULT', 'empty'), (unrendered, 'RESULT_UNCONFIRMED', 'absent'),
                                 (self.card.replace(self.major, self.major + '应用'), 'NO_MATCH', 'cards')):
            with self.subTest(code=code):
                result, button = self.simulate('', [raw] * 6)
                button.click.assert_called_once()
                self.assertFalse(result['ok'])
                self.assertEqual(result['error']['code'], code)
                self.assertEqual(result['nationalSearch']['extract']['state'], state)
                self.assertEqual(result['items'], [])

    def test_no_stale_incomplete_or_suggested_cards(self):
        result, button = self.simulate(self.card, [self.card] * 6)
        button.click.assert_called_once()
        self.assertEqual(result['error']['code'], 'NO_MATCH')
        for html in (self.card.replace('搜索到', '推荐'), self.card.replace('0812)', '0809)'), self.card.replace('08)', '07)'),
                     self.card.replace('学术学位', ''), self.card.replace('一级学科', '专业学位类别'), self.card.replace(self.major, self.major + '应用'),
                     '<div class="ivu-select-dropdown">' + self.card + '</div>', '<div role="listbox">' + self.card + '</div>',
                     '<section hidden>' + self.card + '</section>'):
            with self.subTest(html=html):
                soup, title, _ = national.check_result_page(html)
                self.assertEqual(national.national_rows(soup, title, {'major': self.major}), [])

    def test_dynamic_controls_wait_but_do_not_resubmit(self):
        for counts, gate, expected in [([0, 0, 1], '', 'matched'), ([2], '', 'SEARCH_UNAVAILABLE'),
                                       ([0] * 13, '', 'SEARCH_UNAVAILABLE'), ([0], '<div role="dialog">登录</div>', 'LOGIN_REQUIRED')]:
            with self.subTest(counts=counts, gate=gate):
                page, field, button = MagicMock(), MagicMock(), MagicMock()
                page.url = self.entry
                page.locator.side_effect = [field, button]
                field.count.side_effect = counts
                button.filter.return_value = button
                button.count.return_value = 1
                field.input_value.return_value = self.major
                snapshots = iter([self.title] * len(counts) + [self.title + gate, self.title + self.card])
                stage = {}
                args = (page, {'major': self.major, 'waitMs': 0}, lambda: next(snapshots), lambda: 10000, stage)
                if expected == 'matched':
                    _, matches = national.search_major(*args)
                    self.assertEqual(len(matches), 1)
                    self.assertEqual(stage['stage'], expected)
                    field.fill.assert_called_once()
                    button.click.assert_called_once()
                else:
                    with self.assertRaises(docs.Problem) as exc:
                        national.search_major(*args)
                    self.assertEqual(exc.exception.code, expected)
                    field.fill.assert_not_called()
                    button.click.assert_not_called()
                self.assertLessEqual(field.count.call_count, 13)

    def simulate(self, before, after, *, input_value=None, redirect=False):
        with patch('patchright.sync_api.sync_playwright') as playwright, patch.object(api, 'get') as fetch:
            browser = playwright.return_value.__enter__.return_value.chromium.launch.return_value
            ctx = browser.new_context.return_value
            page = ctx.new_page.return_value
            page.url = self.entry
            page.goto.return_value.status = 200
            page.content.side_effect = [self.title, self.title, self.title + before] + [self.title + text for text in after]
            field, button = MagicMock(), MagicMock()
            field.count.return_value = button.count.return_value = 1
            field.input_value.return_value = input_value or self.major
            button.filter.return_value = button
            page.locator.side_effect = [field, button]
            if redirect:
                def login(**kwargs):
                    route = MagicMock()
                    route.request.url = 'https://account.chsi.com.cn/passport/login'
                    route.request.is_navigation_request.return_value = True
                    route.request.method = 'GET'
                    route.request.resource_type = 'document'
                    ctx.route.call_args.args[1](route)
                    route.abort.assert_called_once()
                    route.continue_.assert_not_called()
                    raise RuntimeError('已阻止的登录跳转')
                button.click.side_effect = login
            result = api.run(dict(url=self.entry, mode='browser', kind='catalog', major=self.major))
            field.fill.assert_called_once()
            self.assertEqual(field.fill.call_args.args, (self.major,))
            self.assertEqual(page.locator.call_count, 2)
            page.goto.assert_called_once()
            browser.close.assert_called_once()
            fetch.assert_not_called()
            return result, button

    def test_submit_once_wait_for_new_table_only(self):
        new = self.table.replace('17所', '19所')
        suggestion = '<div class="ivu-select-dropdown">' + self.table.replace('17所', '33所') + '</div>'
        result, button = self.simulate(self.table, [self.table + suggestion, self.table + new + '<a rel="next">下一页</a>'])
        button.click.assert_called_once()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['nationalSearch']['stage'], 'matched')
        self.assertEqual(result['matchedCount'], 1)
        self.assertEqual(result['items'][0]['institutionCount'], 19)
        self.assertEqual(result['items'][0]['year'], 2026)
        self.assertTrue(result['truncated'])
        self.assertEqual(result['sources'][0]['search'], 'national')

    def test_stale_suggestions_partial_names_and_private_rows_are_not_results(self):
        for raw, code in ((self.table, 'NO_MATCH'),
                          ('<div role="listbox">' + self.table.replace('17所', '42所') + '</div>', 'RESULT_UNCONFIRMED'),
                          (self.table.replace(self.major, self.major + '应用'), 'NO_MATCH'),
                          (self.table.replace('17所', '81所') + '<p>考生姓名 示例甲 考生编号 123456789012345</p>', 'NO_MATCH')):
            with self.subTest(raw=raw):
                result, button = self.simulate(self.table, [raw] * 6)
                button.click.assert_called_once()
                self.assertEqual(result['error']['code'], code)
                self.assertEqual(result['nationalSearch']['stage'], 'clicked')
                self.assertEqual(result['items'], [])
                self.assertNotIn('示例甲', str(result))
                self.assertNotIn('123456789012345', str(result))

    def test_single_school_and_year_filter(self):
        raw = self.title + self.table.replace('招生单位数', '招生单位名称').replace('17所', '（10001）示例大学')
        soup, title, _ = national.check_result_page(raw)
        opts = {'major': '081200', 'year': 2026}
        row, = national.national_rows(soup, title, opts)
        self.assertEqual(row['institution'], '（10001）示例大学')
        self.assertEqual(row['major'], self.major)
        self.assertEqual(national.national_rows(soup, title, dict(opts, year=2025)), [])

    def test_gate_overrides_results_and_aborted_navigation(self):
        for alert, code in [('登录后查询', 'LOGIN_REQUIRED'), ('安全验证', 'ACCESS_CHALLENGE'), ('操作失败', 'SEARCH_REJECTED')]:
            result, button = self.simulate('', [self.table + '<div role="dialog">' + alert + '</div>'])
            button.click.assert_called_once()
            self.assertEqual(result['error']['code'], code)
            self.assertFalse(result['ok'])
        result, button = self.simulate('', [], redirect=True)
        button.click.assert_called_once()
        self.assertEqual(result['error']['code'], 'LOGIN_REQUIRED')
        self.assertEqual(result['nationalSearch']['stage'], 'click_started')
        self.assertNotIn('passport', str(result))

    def test_do_not_submit_unsupported_or_changed_conditions(self):
        result, button = self.simulate('', [], input_value='计算机')
        button.click.assert_not_called()
        self.assertEqual(result['error']['code'], 'MAJOR_MISMATCH')
        with patch.object(api, 'render') as render:
            for options in ({'department': '001'}, {'direction': '人工智能'}, {'major': '*'}, {'kind': 'roster'}, {'pdfOcr': 'force', 'maxOcrPages': 0}):
                request = dict(url=self.entry, mode='browser', major=self.major)
                result = api.run({**request, **options})
                self.assertEqual(result['error']['code'], 'INVALID_INPUT')
            render.assert_not_called()


class Pages(unittest.TestCase):
    def test_auto_prioritizes_catalog_and_brochure_over_incidental_cutoffs(self):
        notice = '<p>复试分数线另行公布。</p>'
        page = CATALOG.replace('<table>', notice + '<table>')
        generic = page.replace('2026年专业目录', '2026年硕士招生')
        for raw in (page, generic):
            result = lookup(raw, kind='auto', major='081200', direction='算法')
            self.assertEqual(result['sources'][0]['kind'], 'catalog')
            self.assertEqual([s['code'] for s in result['items'][0]['subjects']], ['101', '201', '301', '408'])
        result = lookup(BROCHURE.replace('<article>', '<article>' + notice), keyword='491')
        self.assertEqual(result['sources'][0]['kind'], 'brochure')
        self.assertEqual(result['matchedCount'], 1)
        self.assertEqual(lookup(SCORES)['sources'][0]['kind'], 'cutoffs')
        # 即使用户切换了院系，也不能把名单解释成普通目录或简章。
        mixed = page.replace('2026年专业目录', '2026年拟录取名单及专业目录')
        with patch.object(api, 'render', return_value=(URL, mixed, '024计算机学院')):
            result = api.run(dict(url=URL, mode='browser', department='024'))
            self.assertEqual(result['sources'][0]['kind'], 'roster')
            self.assertFalse(result['ok'])

    def test_confirmed_department_with_cutoff_notice(self):
        html = CATALOG.replace('2026年专业目录', '2026年硕士招生').replace('<table>', '<p>复试线见通知</p><table>').replace('初试科目', '业务课一')
        with patch.object(api, 'render', return_value=(URL, html, '024计算机学院')):
            result = api.run(dict(url=URL, mode='browser', department='024', major='081200'))
        self.assertEqual(result['sources'][0]['kind'], 'catalog')
        self.assertEqual(result['matchedCount'], 2)
        self.assertEqual(result['department'], '024计算机学院')

    def test_optional_filters_and_conflicts(self):
        optional = dict(year=0, direction='*', department='*', major='*', keyword='*')
        for raw, kind in ((workbook(), 'roster'), (BROCHURE, 'brochure'), (CATALOG, 'catalog'), (SCORES, 'cutoffs')):
            with self.subTest(kind=kind):
                baseline = lookup(raw, kind=kind)
                self.assertTrue(baseline['ok'])
                self.assertEqual(lookup(raw, kind=kind, **optional), baseline)
        self.assertEqual(lookup(SCORES, year=0, plan='regular', major='081200')['matchedCount'], 2)
        self.assertEqual(api.validate(dict(url=URL, keyword=' 不限 '))['keyword'], '不限')
        with patch.object(api, 'get') as fetch:
            for changes in ({'year': False}, {'year': 1}, {'year': 0.0}, {'keyword': '学制', 'direction': '算法'},
                            {'keyword': '考试', 'major': '081200'}, {'plan': 'special', 'department': '024'},
                            {'kind': 'roster', 'direction': '*全日制'}, {'kind': 'catalog', 'keyword': '不限'}):
                self.assertEqual(api.run(dict(url=URL, **changes))['error']['code'], 'INVALID_INPUT')
            fetch.assert_not_called()

    def test_same_subjects_within_major(self):
        result = lookup(CATALOG, year=2026, direction='自然语言处理', major='081200')
        item, = result['items']
        self.assertEqual(item['major'], '计算机科学与技术')
        self.assertEqual([s['code'] for s in item['subjects']], ['101', '201', '301', '408'])
        self.assertTrue(item['inherited'])
        self.assertEqual(item['retestSubjects'], '程序设计')
        for criteria in ({'year': 2025}, {'major': '085400'}, {'direction': '机器学习'}):
            self.assertEqual(lookup(CATALOG, **criteria)['error']['code'], 'NO_MATCH')
        self.assertEqual(lookup(CATALOG, major='计算机')['matchedCount'], 2)

    def test_table_scope_hidden_and_headers(self):
        extra = '<table><tr><td>081200 计算机</td><td>新表</td><td>同上</td><td>同上</td></tr></table>'
        self.assertEqual(lookup(CATALOG + extra)['matchedCount'], 2)
        hidden = '<div style="display:none"><div style="color:red">' + CATALOG + '</div></div>'
        self.assertFalse(lookup(hidden)['ok'])
        page = '<aside hidden><p hidden>请先登录</p></aside>' + CATALOG
        self.assertEqual(lookup(page)['matchedCount'], 2)
        self.assertFalse(lookup('<title>招生专业目录</title><p>加载中</p>')['ok'])
        self.assertFalse(lookup('<title>2025年拟录取名单</title><p>点击下载名单.xlsx</p>')['ok'])
        self.assertFalse(lookup('<title>招生简章</title><p>学制 学费 报名</p>')['ok'])

    def test_year_and_plan(self):
        result = lookup(SCORES, major='081200', plan='regular')
        self.assertEqual([(s['year'], s['total']) for s in result['items']], [(2026, 355), (2025, 350)])
        special, = lookup(SCORES, year=2026, plan='special')['items']
        self.assertEqual(special['singleScores'], [45, 45, 85, 90])
        self.assertEqual(special['total'], 310)
        self.assertFalse(lookup(SCORES, year=2025, plan='special')['ok'])
        self.assertFalse(lookup(SCORES, major='085400')['ok'])
        self.assertEqual(lookup(SCORES.replace('退役士兵', '普通计划'), plan='regular')['matchedCount'], 3)

    def test_pdf_single_year_near_brochure_title_only(self):
        def lines(*texts, page=1, start=1):
            return [({'page': page, 'line': i}, [text]) for i, text in enumerate(texts, start)]
        cover = lines('2026', '工商管理硕士', '招生简章')
        body = lines('全日制学制及学费请查看附件，考生应依据报考条件完成报名和考试。' * 8, '5.6万元/两年', page=2)
        filters = {'kind': 'auto', 'keyword': '万元'}
        task, records = extract.extract_rows(cover + body, 'pdf', '', '', filters)
        self.assertEqual(task, 'brochure')
        self.assertEqual([row['year'] for row in records], [2026])
        self.assertFalse(extract.extract_rows(cover + body, 'pdf', '', '', dict(filters, year=2025))[1])
        self.assertFalse(extract.extract_rows(cover + body, 'pdf', '2025年招生简章', '', dict(filters, year=2026))[1])
        self.assertEqual(extract.brochure_year(lines('2026', '硕士招生章程'), '', None), 2026)
        for rows in (cover + lines('2025', start=5), lines('2026', '招生简章', page=2), lines('2026', '招生简章', start=25),
                     lines('2026', '报考专业', '招生简章'), lines('2026', '专业目录'), lines('2026', '学费标准')):
            self.assertIsNone(extract.brochure_year(rows, '', None))
        self.assertEqual(extract.brochure_year(lines('2026', '学费标准'), '', 2024), 2024)

    def test_pdf_cover_title_after_eight_ocr_lines(self):
        rows = [({'page': 1, 'line': i}, [f'封面文字第{i}行']) for i in range(1, 13)]
        rows.extend(({'page': 1, 'line': i}, [line]) for i, line in enumerate((
            '2026年招生简章', '一、招生计划',
            '2026年学校计划招收研究生若干名，具体招生专业与人数以正式目录和下达指标为准。',
            '二、报名及考试',
            '考生应按规定报名并参加考试，报考条件和考试科目以专业目录与招生要求为准。',
            '拟录取名单将在复试结束后另行公示。',
            '本校提供全日制培养，学制和学费按招生当年公开标准执行。',
            '咨询电话 12345678901'), 13))
        task, records = extract.extract_rows(rows, 'pdf', '', '', {'kind': 'auto'})
        self.assertEqual(task, 'brochure')
        self.assertTrue(records)
        self.assertTrue(all(row['year'] == 2026 for row in records))
        self.assertNotIn('12345678901', str(records))
        self.assertFalse(any('姓名' in str(row) or '考生编号' in str(row) for row in records))

    def test_hidden_national_login_modal_is_ignored_but_visible_gate_stops(self):
        national.check_result_page('<div class="ivu-modal-hidden"><p>请先登录</p></div>' + CATALOG)
        with self.assertRaises(docs.Problem) as caught:
            national.check_result_page('<div class="ivu-modal"><p>请先登录</p></div>' + CATALOG)
        self.assertEqual(caught.exception.code, 'LOGIN_REQUIRED')
        with self.assertRaises(docs.Problem) as caught:
            national.check_result_page('<div class="ivu-modal"><p>请输入验证码</p></div>' + CATALOG)
        self.assertEqual(caught.exception.code, 'ACCESS_CHALLENGE')

    def test_national_search_stops_before_submit_when_gate_appears(self):
        page = MagicMock()
        page.url = 'https://yz.chsi.com.cn/zsml/'
        field, button = MagicMock(), MagicMock()
        field.count.return_value = 1
        field.input_value.return_value = '计算机科学与技术'
        button.count.return_value = 1
        button.filter.return_value = button
        page.locator.side_effect = [field, button]
        snapshots = iter(('<div>公开专业查询</div>', '<div class="ivu-modal">请先登录</div>'))
        with self.assertRaises(docs.Problem) as caught:
            national.search_major(page, {'major': '计算机科学与技术', 'waitMs': 0}, lambda: next(snapshots), lambda: 10000)
        self.assertEqual(caught.exception.code, 'LOGIN_REQUIRED')
        button.click.assert_not_called()

    def test_pdf_ocr_modes(self):
        deps.load()
        class Page:
            def __init__(self, text, images, failure=False):
                self.extract_text = MagicMock(side_effect=AssertionError('强制识别不得读取 PDF 文字层') if failure else None, return_value=text)
                self.images = images
        class Reader:
            is_encrypted = False
            def __init__(self, stream, *, strict):
                if strict:
                    raise AssertionError('应以兼容模式读取公开附件')
                data = stream.getvalue()
                if b'AUTO' in data:
                    self.pages = [Page('短文字', [object()])]
                elif b'FORCE' in data:
                    self.pages = [Page('不应解析文字层', [], failure=True)]
                else:
                    self.pages = [Page('这是一段足够长的公开招生文字层内容，用于验证关闭本地 OCR 后仍正常读取原文。', [object()])]
        recognized = {'lines': [{'text': '本地识别文字'}], 'ocrWidth': 100, 'ocrHeight': 100, 'truncated': False}
        with patch('pypdf.PdfReader', side_effect=Reader):
            auto = MagicMock(mode='auto')
            auto.read.return_value = recognized
            report = {}
            fmt, rows, cut = docs.parse(b'%PDF-AUTO', ocr=auto, report=report)
            self.assertEqual((fmt, cut, rows[0][1][0]), ('pdf', False, '本地识别文字'))
            self.assertEqual(report['ocrPages'][0]['page'], 1)
            auto.read.assert_called_once()

            force = MagicMock(mode='force')
            force.read.return_value = recognized
            fmt, rows, cut = docs.parse(b'%PDF-FORCE', ocr=force, report={})
            self.assertEqual(rows[0][1][0], '本地识别文字')
            force.read.assert_called_once()

            off = MagicMock(mode='off')
            report = {}
            fmt, rows, cut = docs.parse(b'%PDF-OFF', ocr=off, report=report)
            self.assertEqual((fmt, cut), ('pdf', False))
            self.assertEqual(report['textPages'], [1])
            self.assertIn('公开招生文字层', rows[0][1][0])
            off.read.assert_not_called()

    def test_shared_ocr_page_budget_across_attachments(self):
        deps.load()
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        buf = BytesIO()
        writer.write(buf)
        pdf = buf.getvalue()
        first, second = 'https://grad.example.edu.cn/one.pdf', 'https://grad.example.edu.cn/two.pdf'
        page = ('<title>2026年硕士研究生招生简章</title><article><p>招生计划与考试说明正文。</p>'
                '<a href="/one.pdf">第一个简章附件</a><a href="/two.pdf">第二个简章附件</a></article>')
        class Image:
            def convert(self, mode):
                return self
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        class Bitmap:
            def to_pil(self):
                return Image()
            def close(self):
                pass
        class Page:
            def get_size(self):
                return 200, 200
            def render(self, **kwargs):
                return Bitmap()
            def close(self):
                pass
        class PdfiumDocument:
            def __init__(self, data):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def __getitem__(self, index):
                return Page()
        pdfium = types.ModuleType('pypdfium2')
        pdfium.PdfDocument = PdfiumDocument
        recognized = {'lines': [{'text': '2026年招生简章'}], 'ocrWidth': 100, 'ocrHeight': 100, 'truncated': False}
        with (patch.object(api, 'get', side_effect=[(URL, page.encode()), (first, pdf), (second, pdf)]),
              patch.dict('sys.modules', {'pypdfium2': pdfium}),
              patch('douyin_images.make_engine', return_value=object()),
              patch('douyin_images.ocr_image', return_value=recognized) as recognize):
            result = api.run(dict(url=URL, kind='brochure', pdfOcr='force', maxOcrPages=1, maxAttachments=2))
        self.assertEqual(recognize.call_count, 1)
        self.assertEqual(len(result['sources']), 2)
        self.assertEqual(result['warnings'][0]['url'], second)
        self.assertEqual(result['warnings'][0]['code'], 'OCR_PAGE_LIMIT')

    def test_brochure_and_sensitive_sections(self):
        items = lookup(BROCHURE, year=2027, keyword='招生计划')['items']
        self.assertEqual(len(items), 2)
        self.assertIn('2026年实际招生491人', items[1]['text'])
        self.assertFalse(lookup(BROCHURE, year=2026)['ok'])
        self.assertIn('身份证和准考证', lookup(BROCHURE, keyword='携带')['items'][0]['text'])
        page = BROCHURE.replace('二、考试', '二、联系人 12345678901')
        self.assertNotIn('12345678901', str(lookup(page)))
        fields = '<p>考生姓名 初试成绩</p>'
        self.assertNotIn('考生姓名', str(lookup(page + fields, kind='brochure')))
        self.assertFalse(lookup(page.replace('</article>', fields + '</article>'), kind='brochure')['ok'])

    def test_unsupported_and_blocked_pages(self):
        for page, code in [('<p>请先登录</p>', 'LOGIN_REQUIRED'), ('<input type="password">', 'LOGIN_REQUIRED'), ('<p>请输入验证码</p>', 'ACCESS_CHALLENGE'), ('<title>访问受限</title>', 'ACCESS_CHALLENGE')]:
            result = lookup(page + CATALOG)
            self.assertEqual(result['error']['code'], code)
            self.assertEqual(result['items'], [])
        with patch.object(api, 'render', return_value=(URL, '<p>加载中</p>', None)):
            self.assertEqual(api.run(dict(url=URL, mode='browser'))['error']['code'], 'NO_MATCH')

    def test_department_link_and_mismatch(self):
        nav = b'<a href="/024">024 ' + '计算机学院</a>'.encode()
        target = 'https://grad.example.edu.cn/024'
        for html, expected in ((CATALOG, True), (CATALOG.replace('024 计算机学院', '099 电子学院 备注见计算机学院'), False)):
            with patch.object(api, 'get', side_effect=[(URL, nav), (target, html.encode())]) as fetch:
                result = api.run(dict(url=URL, department='024'))
                self.assertEqual(fetch.call_args.args[0], target)
                self.assertEqual(result['ok'], expected, result)
                if expected:
                    self.assertEqual(result['department'], '024计算机学院')
                else:
                    self.assertEqual(result['error']['code'], 'DEPARTMENT_MISMATCH')
        self.assertEqual(lookup(nav + nav.replace(b'/024', b'/other'), department='024')['error']['code'], 'DEPARTMENT_NOT_FOUND')
        self.assertEqual(lookup(nav.replace(b'/024', b'https://other.edu.cn/024'), department='024')['error']['code'], 'DEPARTMENT_NOT_FOUND')

    def test_browser_dropdown(self):
        with patch('patchright.sync_api.sync_playwright') as playwright, patch.object(api, 'get') as fetch:
            browser = playwright.return_value.__enter__.return_value.chromium.launch.return_value
            page = browser.new_context.return_value.new_page.return_value
            page.url = URL
            page.goto.return_value.status = 200
            page.content.side_effect = ['<select name="yxsdm"><option value="024">计算机学院</option></select>', CATALOG]
            control = page.locator.return_value.filter.return_value
            control.count.return_value = 1
            result = api.run(dict(url=URL, mode='browser', kind='catalog', department='024'))
            self.assertTrue(result['ok'], result)
            self.assertEqual(control.select_option.call_args.kwargs['value'], '024')
            browser.close.assert_called_once()
            fetch.assert_not_called()

    def test_output_and_pagination(self):
        first = lookup(CATALOG, maxItems=1)
        self.assertTrue(first['truncated'])
        self.assertEqual(first['nextOffset'], 1)
        second = lookup(CATALOG, offset=first['nextOffset'])
        self.assertNotIn('nextOffset', second)
        self.assertNotEqual(first['items'], second['items'])
        self.assertFalse(lookup(CATALOG, offset=2)['ok'])
        long_text = BROCHURE.replace('491人', '491人' + '甲' * 600)
        self.assertEqual(lookup(long_text, keyword='491', maxChars=500)['error']['code'], 'OUTPUT_LIMIT')

    def test_same_host_links_limits_and_denial(self):
        page = '<title>2027年拟录取名单</title><a href="/one.xlsx">附件</a><a href="/one.xlsx#p">重复</a><a href="/two.pdf">附件</a><a href="https://other.edu.cn/three.pdf">其他来源</a>'
        target = 'https://grad.example.edu.cn/one.xlsx'
        with patch.object(api, 'get', side_effect=[(URL, page.encode()), (target, workbook())]) as fetch:
            result = api.run(dict(url=URL, maxAttachments=1, year=2025))
            self.assertEqual(result['matchedCount'], 2, result)
            self.assertEqual(result['items'][0]['source'], 1)
            self.assertEqual(result['warnings'], [{'code': 'ATTACHMENT_LIMIT', 'skipped': 1}])
            self.assertEqual(fetch.call_count, 2)
        with patch.object(api, 'get', side_effect=[(URL, page.encode()), docs.Problem('HTTP_ERROR', '来源拒绝', 403)]) as fetch:
            result = api.run(dict(url=URL))
            self.assertFalse(result['ok'])
            self.assertEqual(result['warnings'][0]['status'], 403)
            self.assertEqual(fetch.call_count, 2)
        with patch.object(api, 'get', return_value=(target, b'<html>empty</html>')):
            self.assertEqual(api.run(dict(url=target))['error']['code'], 'INVALID_DOCUMENT')

    def test_parameters_and_safe_failure(self):
        with patch.object(api, 'get') as fetch:
            for url in ('http://a.edu.cn/', 'https://a.edu.cn.example.org/', 'https://a.edu.cn:80/', 'https://user@a.edu.cn/', 'https://127.0.0.1/', 'https://a.edu.cn/login', URL+'?token=private'):
                result = worker.dispatch(dict(op='admissions', url=url))
                self.assertEqual(result['error']['code'], 'INVALID_URL')
                self.assertNotIn('private', json.dumps(result))
            for changes in ({'headers': {}}, {'waitMs': 1}, {'year': True}, {'year': 1999}, {'offset': -1}, {'maxAttachments': 5}, {'kind': 'roster', 'keyword': '甲'}, {'kind': 'catalog', 'plan': 'regular'}, {'direction': ' '}):
                self.assertEqual(api.run(dict(url=URL, **changes))['error']['code'], 'INVALID_INPUT')
            fetch.assert_not_called()
        self.assertTrue(api.allowed_url('https://yz.chsi.com.cn/zsml/'))
        self.assertRaises(docs.Problem, api.remaining, time.monotonic()-1)

    def test_redirect_and_length(self):
        with patch.object(api, 'PublicHTTPSConnection') as connection:
            conn = connection.return_value
            response = conn.getresponse.return_value
            response.status = 302
            response.getheader.return_value = 'https://other.edu.cn/docs.pdf'
            self.assertEqual(api.run(dict(url=URL))['error']['code'], 'REDIRECT_REJECTED')
            self.assertEqual(connection.call_count, 1)
            response.status = 200
            response.getheader.return_value = '30000000'
            self.assertEqual(api.run(dict(url=URL))['error']['code'], 'DOCUMENT_LIMIT')
            response.getheader.return_value = '123'
            response.read1.side_effect = [b'abc', b'']
            self.assertEqual(api.run(dict(url=URL))['error']['code'], 'INCOMPLETE_RESPONSE')
            self.assertEqual(conn.close.call_count, 3)


if __name__ == '__main__':
    unittest.main()
