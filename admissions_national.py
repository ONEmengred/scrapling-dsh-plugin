"""研招网全国目录只通过可见表单发起一次专业搜索，不保存浏览器状态。"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from admissions_documents import Problem
from admissions_extract import CODE, compact, html_page, year_of, ROSTER, IDENTITY


def national_entry(url):
    p = urlsplit(url)
    return p.hostname == 'yz.chsi.com.cn' and p.path.rstrip('/') == '/zsml'


def national_asset(address, method, resource_type, navigation):
    """研招网目录模板使用这三个静态资源域名。只允许浏览器读取对应类型的资源。"""
    if navigation or method not in ('GET', 'HEAD'):
        return False
    extensions = {'script': ('.js',), 'stylesheet': ('.css',), 'font': ('.woff', '.woff2', '.ttf', '.otf')}
    p = urlsplit(address)
    return (p.scheme == 'https' and p.netloc in ('t1.chei.com.cn', 't2.chei.com.cn', 't3.chei.com.cn')
            and p.path.lower().endswith(extensions.get(resource_type, ()))
            and not re.search(r'(?:\.{2}|%|\\)', p.path))


def check_result_page(raw):
    soup, title, text = html_page(raw)
    for dialog in soup.select('.ivu-modal:not(.ivu-modal-hidden), .ivu-message-notice, [role=dialog]'):
        content = compact(dialog.get_text())
        if re.search('验证码|安全验证|频繁|访问受限|访问被拒绝|滑块', content):
            raise Problem('ACCESS_CHALLENGE', '研招网要求验证或限制访问，已停止。请本人在官网查看。')
        if re.search('登录|登陆', content):
            raise Problem('LOGIN_REQUIRED', '研招网弹窗要求本人登录，已停止。请在官网浏览器中完成登录和查询。')
        if '操作失败' in content:
            raise Problem('SEARCH_REJECTED', '研招网提示操作失败，已停止查询。')
    return soup, title, text


def search_major(page, opts, snapshot, timeout, progress=None):
    """在可见输入框填写完整专业，仅点击一次搜索，不点击联想项。"""
    if progress is None:
        progress = {}
    progress['stage'] = 'before_fill'
    needle = compact(opts['major'])
    field = page.locator('.search-box input[placeholder="请输入专业名称"]:visible')
    button = page.locator('.search-box .search-btn button:visible').filter(has_text=re.compile(r'^\s*搜索\s*$'))
    previous = set()

    def key(item):
        return item['majorCode'], item['major'], item.get('institution'), item.get('institutionCount')

    def checked():
        raw = snapshot()
        dom, title, text = check_result_page(raw)
        return raw, national_rows(dom, title, opts), text

    def remember():
        _, rows, _ = checked()
        previous.update(key(row) for row in rows)
    def wait(ms):
        page.wait_for_timeout(min(ms, timeout()))
    if not national_entry(page.url):
        raise Problem('SEARCH_UNAVAILABLE', '当前页面并非研招网的按专业查询入口。')
    # 等待动态控件挂载。每轮先检查访问限制，再判断控件是否唯一。
    for attempt in range(13):
        if attempt:
            wait(400)
        remember()
        inputs, actions = field.count(), button.count()
        if inputs == actions == 1:
            break
        if inputs > 1 or actions > 1:
            raise Problem('SEARCH_UNAVAILABLE', '页面存在多组可见的专业搜索控件，已停止。')
    else:
        raise Problem('SEARCH_UNAVAILABLE', '未找到可用的研招网公开专业搜索框和搜索按钮。')
    if not national_entry(page.url):
        raise Problem('SEARCH_UNAVAILABLE', '填写前页面已离开研招网专业查询入口。')
    field.fill(needle, timeout=timeout())
    progress['stage'] = 'filled'
    wait(900)
    remember()
    if compact(field.input_value(timeout=timeout())) != needle:
        raise Problem('MAJOR_MISMATCH', '检索框与目标专业不一致，已停止。')
    if not national_entry(page.url):
        raise Problem('SEARCH_UNAVAILABLE', '点击搜索前页面已切换，已停止。')
    progress['stage'] = 'click_started'
    button.click(timeout=timeout())
    progress['stage'] = 'clicked'
    wait(max(1400, opts['waitMs']))
    # 旧结果可能在异步更新前一直可见。只在当前页面等待，不刷新或再次提交。
    for attempt in range(6):
        if attempt:
            wait(400)
        raw, rows, text = checked()
        fresh = [row for row in rows if key(row) not in previous]
        if fresh or re.search('暂无数据|没有符合|未查到|没有查询到|搜索无结果', text):
            break
    dom, title, _ = check_result_page(raw)
    report = progress.setdefault('extract', {})
    report['state'] = result_state(dom)
    report['candidates'] = len([card for card in dom.select('.zy-list > .zy-item') if '{{' not in card.get_text()])
    report['matched'] = len(fresh)
    if report['state'] == 'cards' and not fresh:
        report['samples'] = [compact(card.get_text(' '))[:150] for card in dom.select('.zy-list > .zy-item')
                             if '{{' not in card.get_text()][:2]
    if fresh:
        progress['stage'] = 'matched'
    return raw, fresh


def result_state(soup):
    """区分官网明确无结果、结果区未渲染和已出现卡片三种状态。

    研招网用 Vue 渲染结果：服务器返回的原始 HTML 仍带 ``{{ }}`` 模板，
    只有渲染完成后才会出现真实数字和卡片文本。
    """
    nodes = [compact(node.get_text()) for node in soup.select('.search-result, .zy-list, .no-data')]
    if any('{{' in text or '}}' in text for text in nodes):
        return 'absent'
    if any('搜索无结果' in text for text in nodes):
        return 'empty'
    counts = [int(match[1]) for text in nodes if (match := re.fullmatch(r'搜索到(\d{1,6})个相关专业', text))]
    if counts and counts[0] == 0:
        return 'empty'
    if any('{{' not in card.get_text() for card in soup.select('.zy-list > .zy-item')) or counts:
        return 'cards'
    tables = [table for table in soup.select('table')
              if not (table.find_parent('table') or table.find_parent(class_=['search-box', 'ivu-select-dropdown', 'ivu-select-dropdown-list', 'suggestions', 'recommend']) or table.find_parent(attrs={'role': 'listbox'}))]
    if tables:
        return 'cards'
    return 'absent'


def national_cards(soup, year, needle):
    """官网卡片给出学位和所属学科。专业学位只列类别，不列门类。"""
    summaries = soup.select('.search-result')
    if len(summaries) != 1 or not re.fullmatch(r'搜索到[1-9][0-9]{0,5}个相关专业', compact(summaries[0].get_text())):
        return []
    cards = []
    for position, card in enumerate(soup.select('.zy-list > .zy-item'), 1):
        if card.find_parent(class_=['search-box', 'ivu-select-dropdown', 'suggestions', 'recommend']) or card.find_parent(attrs={'role': 'listbox'}):
            continue
        name = card.select_one('.zy-info > .zy-name')
        fields = card.select('.zy-info > .zy-ml > span')
        if not name or not 1 <= len(fields) <= 2:
            continue
        tags = name.select('.zy-tag')
        if len(tags) != 1:
            continue
        degree = compact(tags[0].get_text())
        label = {'学术学位': '一级学科', '专业学位': '专业学位类别'}.get(degree)
        if not label:
            continue
        heading = compact(name.get_text())
        if not heading.endswith(degree):
            continue
        major = re.fullmatch(r'[（(](\d{4}[0-9A-Z]{2})[）)]([\u3400-\u9fffA-Za-z（）()·、\-]{2,60})', heading[:-len(degree)])
        if not major or needle not in major.groups():
            continue
        texts = [compact(field.get_text()) for field in fields]
        if degree == '学术学位':
            if len(texts) != 2:
                continue
            category = re.fullmatch(r'门类\s*[：:]?\s*[（(](\d{2})[）)]([\u3400-\u9fff（）()·]{1,30})', texts[0])
            group = re.fullmatch(label + r'\s*[：:]?\s*[（(](\d{4})[）)]([\u3400-\u9fffA-Za-z（）()·、\-]{2,60})', texts[1])
            if not category or not group or not major[1].startswith(group[1]) or not group[1].startswith(category[1]):
                continue
            category_code, category_name = category[1], category[2]
        else:
            if len(texts) != 1:
                continue
            group = re.fullmatch(label + r'\s*[：:]?\s*[（(](\d{4})[）)]([\u3400-\u9fffA-Za-z（）()·、\-]{2,60})', texts[0])
            if not group or not major[1].startswith(group[1]):
                continue
            category_code, category_name = None, None
        cards.append(dict(location={'card': position}, year=year, majorCode=major[1], major=major[2], degreeType=degree,
                          categoryCode=category_code, category=category_name, disciplineType=label,
                          disciplineCode=group[1], discipline=group[2]))
    return cards


def national_rows(soup, title, opts):
    """仅采信精确匹配的学科卡片或带招生单位信息的表格。"""
    needle = compact(opts['major'])
    if 'direction' in opts or ROSTER.search(title) or IDENTITY.search(soup.get_text(' ', strip=True)):
        return []
    year = year_of(title) or next((year_of(tag.get_text()) for tag in soup.select('h1,h2,.zsml-title,.page-title') if year_of(tag.get_text())), None)
    if 'year' in opts and year != opts['year']:
        return []
    out = national_cards(soup, year, needle)
    for ti, table in enumerate(soup.select('table'), 1):
        if table.find_parent('table') or table.find_parent(class_=['search-box', 'ivu-select-dropdown', 'ivu-select-dropdown-list', 'suggestions', 'recommend']) or table.find_parent(attrs={'role': 'listbox'}):
            continue
        headers = [compact(c.get_text()) for c in table.select('thead th, thead td')]
        if not headers:
            headers = [compact(c.get_text()) for c in table.select('tr:first-child > th')]
        for ri, tr in enumerate(table.select('tr'), 1):
            values = [compact(c.get_text(' ', strip=True)) for c in tr.find_all('td', recursive=False)]
            if len(values) != len(headers) or not values:
                continue
            cells = dict(zip(headers, values))
            major = cells.get('专业名称') or cells.get('专业') or cells.get('招生专业') or ''
            code = cells.get('专业代码', '')
            if not code and (match := CODE.search(major)):
                code = match[1]
                major = CODE.sub('', major).strip('()（）-')
            if not CODE.fullmatch(code) or not re.fullmatch(r'[\u3400-\u9fffA-Za-z（）()·、\-]{2,60}', major):
                continue
            if needle not in (code, major):
                continue
            item = dict(location={'table': ti, 'row': ri}, year=year, majorCode=code, major=major)
            unit = cells.get('招生单位') or cells.get('招生单位名称') or ''
            count = cells.get('招生单位数') or cells.get('招生单位数量') or ''
            if re.fullmatch(r'(?:[（(]?\d{5}[）)]?)?[\u3400-\u9fff（）()·]{2,60}(?:大学|学院|研究院|研究所|中心|学校|医院)', unit):
                item['institution'] = unit
            elif re.fullmatch(r'\d{1,4}(?:所|个)?', count):
                item['institutionCount'] = int(re.match(r'\d+', count)[0])
            else:
                continue
            out.append(item)
    return out
