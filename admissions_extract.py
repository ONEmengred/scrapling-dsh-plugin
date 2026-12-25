"""将公开招生材料转为带出处的字段。名单只保留成绩和经验证的专业代码。"""
from __future__ import annotations

import re
from bs4 import BeautifulSoup
from admissions_documents import Problem, MAX_ROWS, MAX_TEXT, cell

YEAR = re.compile(r'(?<!\d)(20\d{2})\s*年')
CODE = re.compile(r'(?<![0-9A-Za-z])(\d{4}[0-9A-Z]{2})(?![0-9A-Za-z])')
SUBJECT = re.compile(r'(?<![0-9A-Za-z])(?:[①②③④⑤⑥]\s*)?[（(]?([1-9]\d{2})[）)]?\s*(?=[\u4e00-\u9fffA-Za-z])')
ROSTER = re.compile(r'拟录取.{0,10}(?:名单|公示)|(?:名单|公示).{0,8}拟录取')
# 简章经常要求携带身份证和准考证。仅在出现实际编号、个人字段或名单表头时拦截正文。
# 页脚的「京公网安备11010202009747号」这类备案号也是 13 位以上的数字串，紧跟在「备」后，
# 不属于个人身份信息；研招网每个页面都有，若不排除会让全国专业目录页被整体误判。
IDENTITY = re.compile(r'考生姓名|姓名.{0,50}(?:成绩|总分|编号|考生号)|(?:考生编号|考生号|准考证号|身份证号).{0,30}(?:姓名|初试|复试|\d{4}|[＊*]{2})|(?<![\d备])\d{13,}(?!\d)')
BROCHURE = re.compile(r'招生(?:简章|章程)')
CONTACT = re.compile(r'联系人|联系电话|咨询电话|电话|邮箱|@|传真|手机号码|联系方式|通讯地址|老师|热线')
PERSONAL_FIELD = re.compile(r'姓名|考生编号|考生号|准考证号|身份证号|证件号码')


def year_of(text):
    found = YEAR.search(text)
    return int(found[1]) if found else None


def compact(text):
    return re.sub(r'\s+', '', text)


def html_page(raw):
    soup = BeautifulSoup(raw, 'lxml')
    for tag in reversed(soup.select('style,script,template,noscript,[hidden],nav,footer,aside,[aria-hidden=true],.ivu-modal-hidden')):
        tag.decompose()
    for tag in reversed(soup.select('[style]')):
        if re.search(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b', tag.get('style', ''), re.I):
            tag.decompose()
    title = cell(soup.title.get_text()) if soup.title else ''
    full = cell(soup.get_text(' ', strip=True))
    if re.search(r'验证码|安全验证|访问被拒绝|访问受限|Access Denied|Just a moment|请完成验证', title, re.I) or re.search(r'请(?:先)?完成.{0,8}验证|请输入验证码|请求过于频繁|访问被拒绝|人机验证|访问过于频繁|访问被限制|请拖动滑块', full[:1500]):
        raise Problem('ACCESS_CHALLENGE', '页面要求验证或限制访问，已停止。')
    if soup.select_one('input[type=password]') or re.search(r'请(?:您)?(?:先)?登[录陆]|登[录陆]后(?:才能|方可|可|查看|查询)|操作失败.{0,25}登录|登录.{0,25}操作失败', full) or re.search('^登录|用户登录', title):
        raise Problem('LOGIN_REQUIRED', '页面提示登录或操作失败，无法确认公开结果。')
    if len(full) > MAX_TEXT:
        raise Problem('DOCUMENT_LIMIT', '页面文字超过限制。')
    return soup, title, full


def body_of(soup):
    for selector in ('#vsb_content', '.wp_articlecontent', '.v_news_content', 'article', '.article-content', '.news-content', '#article', '.yzw-article', '.article', '.detail', '.content', '.text', 'main'):
        for node in soup.select(selector):
            if len(node.get_text(strip=True)) >= 110 and (node.find('p') or node.find('tr')):
                return node
    return soup.body or soup


def page_rows(root):
    rows, spans, total_text = [], {}, 0
    last_table, table_number = None, 0
    for node in root.find_all(['p', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'caption', 'strong']):
        if node.find_parent('tr') and node.name != 'tr':
            continue
        if node.name == 'strong' and node.find_parent(['p', 'h1', 'h2', 'h3', 'h4', 'h5']):
            continue
        if node.name != 'tr':
            values = [cell(node.get_text())]
        else:
            if node.find('tr'):
                continue
            table = node.find_parent('table')
            if table is not last_table:
                last_table, spans = table, {}
                table_number += 1
            values = []
            def insert_spans():
                while len(values) in spans:
                    col = len(values)
                    remaining, old = spans.pop(col)
                    values.append(old)
                    if remaining > 1:
                        spans[col] = remaining - 1, old
            for item in node.find_all(['td', 'th'], recursive=False):
                insert_spans()
                text = cell(item.get_text(' ', strip=True))
                try:
                    width = min(64, max(1, int(item.get('colspan', 1))))
                    height = min(MAX_ROWS, max(1, int(item.get('rowspan', 1))))
                except ValueError:
                    width, height = 1, 1
                if len(values) + width > 128:
                    raise Problem('DOCUMENT_LIMIT', '页面表格列数过多。')
                for i in range(width):
                    if height > 1:
                        spans[len(values)] = height - 1, text if not i else ''
                    values.append(text if not i else '')
            insert_spans()
        if any(values):
            total_text += sum(map(len, values))
            if total_text > MAX_TEXT:
                raise Problem('DOCUMENT_LIMIT', '合并单元格展开后文字过多。')
            location = {'block': len(rows) + 1}
            if node.name == 'tr':
                location['table'] = table_number
            rows.append((location, values))
        if len(rows) > MAX_ROWS:
            raise Problem('DOCUMENT_LIMIT', '页面表格行数过多。')
    return rows


def number(text):
    if re.fullmatch(r'\d{1,3}(?:\.\d{1,8})?', text):
        value = float(text)
        if 0 <= value <= 500:
            return value
    return None


def group_of(loc):
    return loc.get('sheet'), loc.get('table')


def roster(rows, year, kind):
    columns, prev_group, pdf_header = {}, None, False
    base_year = year
    for loc, values in rows:
        if group_of(loc) != prev_group:
            columns, prev_group, pdf_header = {}, group_of(loc), False
            if 'sheet' in loc:
                year = base_year
        line = ' '.join(values)
        if ROSTER.search(compact(line)):
            year = year_of(line) or year
            columns, pdf_header = {}, False
            continue
        if '姓名' in line or '考生编号' in line or '准考证' in line:
            columns = {}
            pdf_header = bool(re.search(r'初试.{0,22}复试.{0,22}(?:总成绩|综合成绩|总分)', line))
            for i, v in enumerate(values):
                v = compact(v)
                if '专业代码' in v:
                    columns['majorCode'] = i
                elif '占比' not in v and '比例' not in v and '权重' not in v:
                    if re.match('初试(?:总分|成绩|分数|$)', v):
                        columns['initial'] = i
                        columns['converted'] = '百分制' in v or '折合' in v
                    elif re.match('复试(?:成绩|总分|分数|$)', v):
                        columns['retest'] = i
                    elif re.match('^(?:总成绩|综合成绩|最终成绩|总分|录取成绩)', v):
                        columns['total'] = i
            continue
        if kind == 'pdf' and pdf_header:
            if not re.search(r'\d{8,}|\d{2,}[*＊]{2,}', line):
                continue
            found = re.search(r'(?<![\d.])(\d{1,3}(?:\.\d+)?)\s+(\d{1,3}(?:\.\d+)?)\s+(\d{1,3}(?:\.\d+)?)(?![\d.])', line)
            if not found:
                continue
            scores = dict(zip(('initial', 'retest', 'total'), map(number, found.groups())))
        else:
            scores = {k: number(values[i]) for k, i in columns.items() if k in ('initial', 'retest', 'total') and i < len(values)}
        scores = {k: v for k, v in scores.items() if v is not None}
        if len(scores) < 2:
            continue
        if columns.get('converted'):
            scores['initialScale'] = '折合分'
        i = columns.get('majorCode', len(values))
        if i < len(values) and CODE.fullmatch(values[i]):
            scores['majorCode'] = values[i]
        yield dict(year=year, location=loc, **scores)


def cutoffs(rows, year):
    active, base_year, prev_group = False, year, None
    for loc, values in rows:
        if group_of(loc) != prev_group:
            active, prev_group = False, group_of(loc)
            if 'sheet' in loc:
                year = base_year
        line = ' '.join(values)
        flat = compact(line)
        if (y := year_of(flat)) and re.search('分数线|复试线|基本要求|^20..年$', flat):
            year = y
            active = False
        if re.search('总分|总成绩', flat) and re.search('政治|外语|单科|业务课', flat):
            active = True
            continue
        if not active or not year:
            continue
        match = CODE.search(line)
        if not match:
            continue
        tail = line[match.end():]
        numbers = re.search(r'((?:\s+\d{1,3}){2,4})\s+(\d{3})\s*$', tail)
        if not numbers:
            continue
        singles, total = list(map(int, numbers[1].split())), int(numbers[2])
        if any(n > 300 for n in singles) or not 100 <= total <= 500 or sum(singles) > total:
            continue
        label = compact(tail[:numbers.start()])
        special = re.search(r'退役|士兵|专项|强军|骨干|少数民族|单独考试|援藏|支援|单考', label)
        name = re.split(r'[（(]', label)[0]
        yield dict(location=loc, year=year, majorCode=match[1], major=name[:80], plan='special' if special else 'regular', label=label[:120], singleScores=singles, total=total)


def subjects(text):
    matches = list(SUBJECT.finditer(text))
    result = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        name = compact(text[m.end():end]).strip('，、,。/|；;')
        if name and len(name) < 90:
            result.append({'code': m[1], 'name': name})
    return result


def catalog(rows, year):
    code, name, previous, previous_retest, previous_group = '', '', [], '', None
    base_year = year
    exam_cols, retest_col, major_col, direction_col = [], None, None, None
    for loc, cells in rows:
        if group_of(loc) != previous_group:
            code, previous, previous_retest, previous_group = '', [], '', group_of(loc)
            exam_cols, retest_col, major_col, direction_col = [], None, None, None
            if 'sheet' in loc:
                year = base_year
        line = ' '.join(cells)
        if (y := year_of(line)) and '专业目录' in line:
            year, code, previous, previous_retest = y, '', [], ''
        if re.search('考试科目|初试科目|业务课一|科目一', line) and not CODE.search(line):
            exam_cols = [i for i, v in enumerate(cells) if re.search('考试科目|初试科目|^科目[一二三四1234]|^业务课|^外国语|^政治', compact(v))]
            retest_col = next((i for i, v in enumerate(cells) if '复试科目' in v), None)
            major_col = next((i for i, v in enumerate(cells) if compact(v) in ('专业名称', '招生专业')), None)
            direction_col = next((i for i, v in enumerate(cells) if compact(v) in ('研究方向', '方向名称')), None)
            code, previous, previous_retest = '', [], ''
            continue
        # 只识别前置专业字段，避免把备注中的邮编或其他学院代码继承给下一行。
        first = cells[0]
        match = CODE.search(first)
        if not match and major_col is not None and len(cells) > major_col:
            match = CODE.search(' '.join(cells[:major_col + 1]))
        if match:
            candidate = match[1]
            if code != candidate:
                previous, previous_retest = [], ''
            code = candidate
            suffix = first[match.end():]
            if major_col is not None and major_col < len(cells):
                suffix = CODE.sub('', cells[major_col], count=1)
            suffix = re.sub(r'^[（(](?:专业学位|学术学位)[）)]', '', compact(suffix))
            name = re.split(r'研究方向|【|[①②③④]|(?<!\d)\d{3}(?!\d)|▲|★', suffix)[0][:80]
            if not name and len(cells) > 1 and re.fullmatch(r'[\u4e00-\u9fff（）]{2,36}', cells[1]):
                name = cells[1]
        elif re.match(r'^\d{3}\s*\D.*(?:学院|学系|研究院|中心|系)$', first):
            code, previous, previous_retest = '', [], ''
        if not code:
            continue
        if len(cells) == 1 and match:
            exam = first[match.end():]
        elif exam_cols:
            exam = ' '.join(cells[i] for i in exam_cols if i < len(cells))
        else:
            exam = next((v for v in cells[1:] if '①' in v and SUBJECT.search(v)), '')
        inherited = compact(exam) in ('同上', '同上。', '同前')
        courses = previous if inherited else subjects(exam)
        if not courses or (not inherited and not exam_cols and len(courses) < 2):
            if exam.strip() and not inherited:
                previous, previous_retest = [], ''
            continue
        previous = courses
        retest = cells[retest_col] if retest_col is not None and retest_col < len(cells) else ''
        if not retest:
            extra = next((v for v in cells[1:] if '复试科目' in v), '')
            retest = re.split(r'二、|同等学力', extra.partition('复试科目')[2])[0].lstrip('：: ')
        if compact(retest) in ('同上', '同上。'):
            retest = previous_retest
        previous_retest = retest
        direction = '' if match else first
        if direction_col is not None and direction_col < len(cells):
            direction = cells[direction_col]
        elif '研究方向' in first:
            direction = first.partition('研究方向')[2].lstrip('：: ')
        record = dict(location=loc, year=year, majorCode=code, major=name, direction=direction[:700], subjects=courses, inherited=inherited)
        if retest:
            record['retestSubjects'] = retest[:500]
        mode = re.search('非全日制|全日制', ' '.join(cells[:2]))
        if mode:
            record['studyMode'] = mode[0]
        yield record


def brochure_year(rows, title, fallback):
    """仅把首页紧邻简章标题的独立四位数视作招生年度，不按查询条件补年份。"""
    lines = [compact(' '.join(values)) for loc, values in rows[:24]
             if loc.get('page') == 1 and loc.get('line', 1) <= 24]
    years = [(i, int(line)) for i, line in enumerate(lines) if re.fullmatch(r'20[0-9]{2}', line)]
    if not years:
        return fallback
    # 中间允许一行学位名称，避免把费用、页码和正文中的其他数字当作年份。
    candidates = set()
    for i, value in years:
        nearby = lines[i + 1:i + 3]
        if nearby and re.fullmatch(r'[\u3400-\u9fffA-Za-z（）()·]{0,40}招生(?:简章|章程)', nearby[0]):
            candidates.add(value)
        elif (len(nearby) == 2 and re.fullmatch(r'[\u3400-\u9fffA-Za-z（）()·]{0,36}(?:硕士|博士|研究生|MBA|MPA)', nearby[0])
              and BROCHURE.fullmatch(nearby[1])):
            candidates.add(value)
    if not candidates:
        return fallback
    evidence = {value for _, value in years}
    evidence.update(int(y) for line in [title, *lines] for y in YEAR.findall(line))
    if fallback is not None:
        evidence.add(fallback)
    return next(iter(candidates)) if len(evidence) == 1 else None


def brochure(rows, year):
    section = ''
    for loc, values in rows:
        paragraph = ' '.join(values).strip()
        if not paragraph or CONTACT.search(compact(paragraph)) or PERSONAL_FIELD.search(compact(paragraph)):
            continue
        if re.search(r'\d{7,}|(?:\d[ -]*){11,}', paragraph):
            continue
        if re.match(r'^[一二三四五六七八九十百]+[、.]', paragraph) and len(paragraph) <= 60:
            section = re.sub(r'(?<!\d)\d{7,}(?!\d)', '〔已隐去〕', paragraph)
        yield dict(location=loc, year=year, section=section, text=re.sub(r'(?<!\d)\d{7,}(?!\d)', '〔已隐去〕', paragraph))


def extract_rows(rows, kind, title, context, options):
    sample = ' '.join(' '.join(values) for _, values in rows[:8])[:1900]
    # 画册封面的校名、英文和标志可能各占多行。只在首页扩展标题识别范围。
    cover = ''
    if kind == 'pdf':
        cover = ''.join(compact(' '.join(values)) for loc, values in rows[:24] if loc.get('page') == 1)[:1200]
    brochure_title = bool(BROCHURE.search(compact(title)) or BROCHURE.search(cover))
    head = title + ' ' + sample
    text = '\n'.join(' '.join(values) for _, values in rows)
    # 只排除简章里明确说明将来公示的完整句子。标题、名单表头和实际编号仍优先拦截。
    def notice(line):
        return (brochure_title and not PERSONAL_FIELD.search(line) and not IDENTITY.search(line)
                and re.fullmatch(r'[^。！？]{0,50}拟录取名单(?:将于|将在|另行|由学校统一|将另行)[^。！？]{1,70}[。！？]', line))
    sample_list = []
    for _, values in rows[:8]:
        line = compact(' '.join(values))
        if not notice(line):
            sample_list.append(line)
    is_list = bool(ROSTER.search(compact(title)) or ROSTER.search(''.join(sample_list)[:240]))
    has_personal = bool(IDENTITY.search(text))
    # 附件有独立标题时以附件所标年度为准，避免把同期通知年份赋给历年附件。
    year = year_of(title) or year_of(cover) or year_of(sample) or year_of(context[:1200])
    if kind != 'html':
        year = year_of(sample[:240]) or year
    task = options['kind']
    if task == 'auto':
        # 先保护名单。目录或简章的说明也会提到复试线，不能只按该词判断。
        if is_list:
            task = 'roster'
        elif 'department' in options or '专业目录' in compact(title):
            task = 'catalog'
        elif brochure_title:
            task = 'brochure'
        elif any(re.search('专业|研究方向', line) and re.search('考试科目|初试科目|科目一', line)
                 for line in (compact(' '.join(values)) for _, values in rows[:8])):
            task = 'catalog'
        elif BROCHURE.search(compact(sample[:120])):
            task = 'brochure'
        elif re.search('复试分数线|复试线|复试基本要求', head):
            task = 'cutoffs'
        else:
            task = 'catalog'
    if ('department' in options and task != 'catalog') or ('keyword' in options and task != 'brochure'):
        return task, []
    if task == 'brochure' and kind == 'pdf':
        year = brochure_year(rows, title, year)
        # 画册中的多个咨询电话可能连成一串。先剔除联系方式，其他行仍要检查名单和个人字段。
        clean = []
        for loc, values in rows:
            line = compact(' '.join(values))
            if CONTACT.search(line) and not PERSONAL_FIELD.search(line):
                continue
            clean.append((loc, values))
        rows = clean
        text = '\n'.join(' '.join(values) for _, values in rows)
        lines = [compact(' '.join(values)) for _, values in rows]
        has_personal = bool(IDENTITY.search(text) or any(PERSONAL_FIELD.search(line) for line in lines)
                            or ROSTER.search(''.join(line for line in lines if not notice(line))))
    if task == 'roster':
        records = roster(rows, year, kind) if is_list else ()
    elif is_list or has_personal:
        records = ()
    elif task == 'brochure':
        keys = set(re.findall('报考条件|报名|考试|招生计划|学制|学费|录取|招生规模|培养目标|招生类型|招生对象', text))
        evidence = (brochure_title or BROCHURE.search(compact(head))) and len(text) >= 180 and len(keys) >= 2 and re.search('[。！？]', text)
        records = brochure(rows, year) if evidence else ()
    elif task == 'cutoffs':
        records = cutoffs(rows, year) if re.search('复试|分数线', head) else ()
    else:
        records = catalog(rows, year)
    result = []
    for item in records:
        if 'year' in options and item.get('year') != options['year']:
            continue
        if 'major' in options:
            key = compact(options['major'])
            if key != item.get('majorCode') and (CODE.fullmatch(key) or key not in compact(item.get('major', ''))):
                continue
        if 'direction' in options and compact(options['direction']) not in compact(item.get('direction', '')):
            continue
        if options.get('plan', 'all') != 'all' and item.get('plan') != options['plan']:
            continue
        if 'keyword' in options and compact(options['keyword']) not in compact(item.get('text', '') + item.get('section', '')):
            continue
        result.append(item)
    return task, result
