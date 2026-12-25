"""公开研招页面和附件的有界读取。只跟随页面明示的同源目录选项和附件。"""
from __future__ import annotations

import hashlib
import json
import re
import ssl
import time
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, quote, unquote

from admissions_national import national_entry, national_asset, search_major
from admissions_documents import MAX_BYTES, Problem, identify, parse, PdfOcr
from admissions_extract import html_page, page_rows, body_of, extract_rows, compact
from douyin_images import ImageError, PublicHTTPSConnection, public_address

FILE = re.compile(r'\.(?:pdf|xlsx?)$', re.I)
NUMBERS = {'timeoutMs': (30000, 1000, 120000), 'waitMs': (0, 0, 10000), 'maxChars': (20000, 500, 100000), 'maxItems': (50, 1, 200), 'maxAttachments': (2, 0, 4), 'maxOcrPages': (6, 0, 12), 'offset': (0, 0, 12000)}


def allowed_url(url, origin=None):
    if not isinstance(url, str) or len(url) > 2048 or re.search(r'[\s\\\x00-\x1f\x7f]', url):
        return False
    try:
        p = urlsplit(url)
        host = p.hostname or ''
        if p.scheme != 'https' or p.netloc.lower() not in (host, host + ':443') or (origin and host != urlsplit(origin).hostname):
            return False
        if not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+edu\.cn|yz\.chsi\.com\.cn', host):
            return False
        if re.search(r'/(?:login|logout|passport|signin|admin|register|delete|pay)(?:[./?]|$)', unquote(p.path), re.I):
            return False
        return not any(re.search('token|secret|password|cookie|auth|sign(?:ature)?$|ticket|session|credential|api.?key', k, re.I) for k, _ in parse_qsl(p.query, keep_blank_values=True))
    except ValueError:
        return False


def validate(request):
    opts = {'kind': 'auto', 'mode': 'http', 'plan': 'all', 'pdfOcr': 'auto', **request}
    if opts['pdfOcr'] not in ('auto', 'off', 'force'):
        raise Problem('INVALID_INPUT', 'PDF 识别模式应为 auto、off 或 force。')
    if not allowed_url(opts.get('url')):
        raise Problem('INVALID_URL', '请提供高校 edu.cn 或研招网 yz.chsi.com.cn 的公开 HTTPS 页面或附件。')
    if opts['kind'] not in ('auto', 'catalog', 'brochure', 'cutoffs', 'roster') or opts['mode'] not in ('http', 'browser') or opts['plan'] not in ('regular', 'special', 'all'):
        raise Problem('INVALID_INPUT', '不支持的材料类型、查询模式或计划类型。')
    filters = {'major', 'direction', 'department', 'keyword'}
    if set(opts) - filters - set(NUMBERS) - {'op', 'url', 'year', 'mode', 'kind', 'plan', 'pdfOcr'}:
        raise Problem('INVALID_INPUT', '仅支持公开研招工具声明的参数。')
    for key in filters.intersection(opts):
        v = opts[key]
        if not isinstance(v, str) or not v.strip() or len(v) > 80 or re.search(r'[\x00-\x1f]', v):
            raise Problem('INVALID_INPUT', '筛选条件必须为 1 到 80 个可见字符。')
        # 只将独立的星号视为省略。简章和方向中的“不限”等文字仍可按原文查询。
        if v.strip() == '*':
            del opts[key]
        else:
            opts[key] = v.strip()
    for k, (default, lo, hi) in NUMBERS.items():
        v = opts.setdefault(k, default)
        if type(v) is not int or not lo <= v <= hi:
            raise Problem('INVALID_INPUT', f'{k} 需要 {lo} 到 {hi} 的整数。')
    if 'year' in opts:
        year = opts['year']
        if type(year) is not int or (year != 0 and not 2000 <= year <= 2099):
            raise Problem('INVALID_INPUT', '年份应为 2000 到 2099 之间的整数，0 表示不限年份。')
        if year == 0:
            del opts['year']
    if opts['mode'] == 'http' and opts['waitMs']:
        raise Problem('INVALID_INPUT', '额外等待仅适用于浏览器模式。')
    if ('major' in opts and opts['kind'] == 'brochure') or ('keyword' in opts and opts['kind'] not in ('auto', 'brochure')) or (('department' in opts or 'direction' in opts) and opts['kind'] not in ('auto', 'catalog')) or (opts['plan'] != 'all' and opts['kind'] not in ('auto', 'cutoffs')):
        raise Problem('INVALID_INPUT', '筛选条件与所选材料类型不兼容。')
    if opts['kind'] == 'auto':
        catalog_only = 'department' in opts or 'direction' in opts
        if ('keyword' in opts and (catalog_only or 'major' in opts or opts['plan'] != 'all')) or (catalog_only and opts['plan'] != 'all'):
            raise Problem('INVALID_INPUT', '无法同时按简章、目录或复试线的专用条件筛选。')
    if opts['pdfOcr'] == 'force' and not opts['maxOcrPages']:
        raise Problem('INVALID_INPUT', '强制识别时请至少允许一页 OCR。')
    if national_entry(opts['url']) and opts['mode'] == 'browser':
        if not opts.get('major') or opts['kind'] not in ('auto', 'catalog') or any(k in opts for k in ('keyword', 'department', 'direction')) or opts['plan'] != 'all':
            raise Problem('INVALID_INPUT', '研招网查询请填写专业全名或代码，院系和方向请在高校目录中筛选。')
        if not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9（）()·、与\- ]{2,60}', opts['major']):
            raise Problem('INVALID_INPUT', '请提供研招网公开的专业名称或六位代码。')
    return opts


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise Problem('TIMEOUT', '已达到本次查询的总时限。')
    return seconds


def get(url, deadline):
    current = url
    for _ in range(4):
        if not allowed_url(current, url):
            raise Problem('REDIRECT_REJECTED', '跳转超出了公开来源范围。')
        p = urlsplit(current)
        conn = PublicHTTPSConnection(p.hostname, context=ssl.create_default_context(), timeout=min(20, remaining(deadline)))
        try:
            target = quote(urlunsplit(('', '', p.path or '/', p.query, '')), safe="/%?=&+;:,@!$()'~-._*")
            conn.request('GET', target, headers={'Accept-Encoding': 'identity', 'User-Agent': 'Scrapling-DSH/0.5.4'})
            sock = conn.sock
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader('Location')
                if not location:
                    break
                current = urljoin(current, location)
                continue
            if response.status != 200:
                raise Problem('HTTP_ERROR', f'来源返回 HTTP {response.status}。', response.status)
            size = response.getheader('Content-Length')
            if size and (not size.isdigit() or int(size) > MAX_BYTES):
                raise Problem('DOCUMENT_LIMIT', '响应超过允许大小或长度声明无效。')
            data = bytearray()
            while len(data) <= MAX_BYTES:
                sock.settimeout(min(12, remaining(deadline)))
                block = response.read1(min(65536, MAX_BYTES + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            if len(data) > MAX_BYTES:
                raise Problem('DOCUMENT_LIMIT', '响应超过 12 MiB。')
            if size and len(data) != int(size):
                raise Problem('INCOMPLETE_RESPONSE', '实际响应与声明长度不符。')
            return current, bytes(data)
        except ImageError:
            raise Problem('ADDRESS_REJECTED', '来源域名没有解析为可用的公网地址。') from None
        except TimeoutError:
            raise Problem('TIMEOUT', '来源响应超时。') from None
        except OSError:
            raise Problem('NETWORK_ERROR', '公开页面或附件连接失败，请检查来源和 TLS。') from None
        finally:
            conn.close()
    raise Problem('REDIRECT_REJECTED', '跳转次数过多或跳转地址无效。')


def choose(soup, url, department):
    needle = compact(department)
    found = {}
    for link in soup.select('a[href]'):
        label = compact(link.get_text())
        if not label or len(label) > 80:
            continue
        key = re.match(r'^\d{2,5}(?!\d)', label)
        if needle != label and not (key and needle in (key[0], label[key.end():])):
            continue
        target = urljoin(url, link['href']).split('#')[0]
        if allowed_url(target, url) and not FILE.search(urlsplit(target).path) and not link['href'].startswith('#'):
            found[target] = label
    if len(found) == 1:
        return next(iter(found.items()))
    raise Problem('DEPARTMENT_NOT_FOUND', '没有唯一匹配的公开院系链接，请使用完整院系名或代码。')


def confirm_department(rows, title, selection):
    """院系列表和备注中出现目标名称，不能证明已经切换到目标院系。"""
    code = re.match(r'^\d{2,5}', selection)
    name = selection[code.end():] if code else selection
    if not name:
        return False
    for value in [compact(cells[0]) for _, cells in rows[:8] if cells] + [compact(title)]:
        if value in (name, selection) or (not code and re.sub(r'^\d{2,5}', '', value) == name):
            return True
        if code and re.match(r'^\d{2,5}(?!\d)', value) and not value.startswith(code[0]):
            continue
        if re.fullmatch(r'(?:\d{2,5})?' + re.escape(name) + r'(?:招生)?(?:专业)?目录', value):
            return True
    return False


def links(soup, url):
    seen = set()
    for link in soup.select('a[href], iframe[src], embed[src], .wp_pdf_player[pdfsrc]'):
        dest = urljoin(url, link.get('pdfsrc') or link.get('href') or link.get('src') or '').split('#')[0]
        if dest not in seen and allowed_url(dest, url) and FILE.search(urlsplit(dest).path):
            seen.add(dest)
            yield dest


def render(url, deadline, opts, progress=None):
    """使用无登录上下文，仅操作可见的专业查询和院系选择控件。"""
    from patchright.sync_api import sync_playwright
    resolved = set()
    nationwide = national_entry(url)
    stopped = []

    def route_request(route):
        request = route.request
        address = request.url
        try:
            p = urlsplit(address)
            host = p.hostname or ''
            trusted = allowed_url(address, url)
            if not request.is_navigation_request() and request.resource_type in ('script', 'stylesheet', 'font'):
                if nationwide:
                    trusted |= national_asset(address, request.method, request.resource_type, False)
                trusted |= p.scheme == 'https' and p.netloc == host and (host.endswith(('.chsi.com.cn', '.chsi.cn')) or allowed_url(address))
            # 仅允许研招网的公开专业查询控件自行发送同源目录请求。
            form = (nationwide and request.method == 'POST' and request.resource_type in ('xhr', 'fetch')
                    and p.path.startswith('/zsml/') and not re.search(r'(?:\.{2}|%|\\)', p.path))
            if nationwide and (request.is_navigation_request() or request.resource_type in ('xhr', 'fetch')):
                if host in ('account.chsi.com.cn', 'passport.chsi.com.cn') or re.search('/(?:login|passport|signin)(?:[./]|$)', p.path, re.I):
                    stopped.append(('LOGIN_REQUIRED', '研招网要求本人登录，请在官网浏览器中完成。', None))
            if stopped or not trusted or (request.method not in ('GET', 'HEAD') and not form) or request.resource_type in ('image', 'media'):
                return route.abort()
            if host not in resolved:
                public_address(host)
                resolved.add(host)
        except (ImageError, ValueError):
            return route.abort()
        return route.continue_()

    def timeout():
        return max(1, int(remaining(deadline) * 1000))

    with sync_playwright() as api:
        browser = api.chromium.launch(headless=True, timeout=timeout())
        try:
            ctx = browser.new_context(accept_downloads=False, service_workers='block', ignore_https_errors=False)
            ctx.route('**/*', route_request)
            page = ctx.new_page()
            alerts = []
            def dismiss(dialog):
                alerts.append(dialog.message[:150])
                dialog.dismiss()
            page.on('dialog', dismiss)
            def record_denial(response):
                if (response.status in (401, 403, 429) and response.request.resource_type in ('document', 'xhr', 'fetch')
                        and urlsplit(response.url).hostname == 'yz.chsi.com.cn'):
                    code = 'LOGIN_REQUIRED' if response.status == 401 else 'ACCESS_CHALLENGE'
                    stopped.append((code, '研招网要求登录或限制访问，已停止查询。', response.status))
            if nationwide:
                page.on('response', record_denial)
            def snapshot():
                if stopped:
                    raise Problem(*stopped[0])
                if not allowed_url(page.url, url):
                    raise Problem('REDIRECT_REJECTED', '浏览器最终页面超出来源范围。')
                if any(re.search('登录|登陆', message) for message in alerts):
                    raise Problem('LOGIN_REQUIRED', '页面弹窗要求登录，已停止。')
                if any(re.search('验证|不可访问|访问受限|拒绝访问', message) for message in alerts):
                    raise Problem('ACCESS_CHALLENGE', '页面限制访问，已停止。')
                raw = page.content()
                if len(raw.encode()) > MAX_BYTES:
                    raise Problem('DOCUMENT_LIMIT', '浏览器页面超过 12 MiB。')
                return raw
            selection = None
            for hop in range(2):
                response = page.goto(url, timeout=timeout(), wait_until='domcontentloaded')
                if stopped:
                    raise Problem(*stopped[0])
                if not response or response.status != 200:
                    status = response.status if response else None
                    raise Problem('HTTP_ERROR', '浏览器没有获得有效页面。', status)
                if opts['waitMs']:
                    page.wait_for_timeout(min(timeout(), opts['waitMs']))
                raw = snapshot()
                soup, _, _ = html_page(raw)
                if nationwide:
                    result, matches = search_major(page, opts, snapshot, timeout, progress)
                    return page.url, result, matches
                if hop or 'department' not in opts:
                    return page.url, raw, selection
                try:
                    url, selection = choose(soup, page.url, opts['department'])
                except Problem:
                    # 部分院校用下拉框在同页切换数据，只操作公开院系选择控件。
                    choices = []
                    for i, dropdown in enumerate(soup.select('select')):
                        if not re.search('院系|学院|系所|yxsdm|department|faculty', str(dropdown)[:3000], re.I):
                            continue
                        for j, option in enumerate(dropdown.select('option')):
                            label = compact(option.get_text())
                            if compact(opts['department']) in (label, re.sub(r'^\d+', '', label), option.get('value')):
                                choices.append((i, j, label))
                    if len(choices) != 1:
                        raise
                    i, j, selection = choices[0]
                    # 通过可见选项文字定位，隐藏控件不会影响可见控件的序号。
                    choice = soup.select('select')[i].select('option')[j]
                    control = page.locator('select:visible').filter(has=page.get_by_text(choice.get_text(strip=True), exact=True))
                    if control.count() != 1 or not control.is_visible():
                        raise Problem('DEPARTMENT_NOT_FOUND', '院系选项不可见。')
                    if choice.has_attr('value'):
                        control.select_option(value=choice['value'], timeout=timeout())
                    else:
                        control.select_option(label=choice.get_text(strip=True), timeout=timeout())
                    page.wait_for_timeout(min(timeout(), opts['waitMs'] or 700))
                    return page.url, snapshot(), selection
        except Problem:
            raise
        except Exception:
            # 浏览器在取消登录跳转时也可能抛出导航异常，优先保留已确认的停止原因。
            if stopped:
                raise Problem(*stopped[0]) from None
            raise
        finally:
            browser.close()


def decode(data):
    for encoding in ('utf-8-sig', 'gb18030'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise Problem('INVALID_DOCUMENT', '网页文字编码不受支持。')


def query(opts, progress=None):
    start = opts['url']
    deadline = time.monotonic() + opts['timeoutMs'] / 1000
    sources, records, warnings = [], [], []
    partial, selection = False, None
    national = national_entry(start) and opts['mode'] == 'browser'
    ocr = PdfOcr(opts['pdfOcr'], opts['maxOcrPages'], deadline)

    def add(url, kind, rows, title='', context='', data=None, cut=False):
        nonlocal partial
        task, matches = extract_rows(rows, kind, title, context, opts)
        source = dict(url=url, format=kind, kind=task, matchedCount=len(matches), truncated=cut)
        if data is not None:
            source.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
        partial |= cut
        sources.append(source)
        for record in matches:
            records.append(dict(source=len(sources) - 1, **record))

    def document(url, data, title=''):
        if not identify(data) and data.lstrip().startswith(b'<'):
            html_page(decode(data))
            raise Problem('INVALID_DOCUMENT', '附件地址返回了网页，未读取到附件内容。', 200)
        report = {}
        kind, rows, cut = parse(data, ocr=ocr, report=report)
        add(url, kind, rows, title=title, data=data, cut=cut)
        if report:
            sources[-1]['pdf'] = report
            for code in sorted({e['code'] for e in report['skippedPages']}):
                warnings.append(dict(source=len(sources)-1, code=code, pages=[e['page'] for e in report['skippedPages'] if e['code'] == code]))

    if opts['mode'] == 'browser' and not FILE.search(urlsplit(start).path):
        if national:
            url, raw, matches = render(start, deadline, opts, progress)
        else:
            url, raw, selection = render(start, deadline, opts)
    else:
        url, data = get(start, deadline)
        if identify(data):
            if 'department' in opts:
                raise Problem('DEPARTMENT_NOT_FOUND', '院系选择需要公开目录页面。')
            document(url, data)
            raw = None
        else:
            raw = decode(data)
    if raw is not None:
        soup, title, full = html_page(raw)
        if FILE.search(urlsplit(url).path):
            raise Problem('INVALID_DOCUMENT', '附件地址返回了网页，未读取到附件内容。', 200)
        if opts.get('department') and not selection:
            target, selection = choose(soup, url, opts['department'])
            if target != url:
                url, data = get(target, deadline)
                soup, title, full = html_page(decode(data))
        root = body_of(soup)
        rows = page_rows(root)
        if selection and not confirm_department(rows, title, selection):
            raise Problem('DEPARTMENT_MISMATCH', '结果正文无法确认所选院系，已拒绝使用默认页面数据。')
        if national:
            if not allowed_url(url, start) or not (national_entry(url) or urlsplit(url).path.startswith('/zsml/')):
                raise Problem('REDIRECT_REJECTED', '专业搜索结果离开了研招网目录，已停止。')
            partial = bool(soup.select_one('.ivu-page-next:not(.ivu-page-disabled), a[rel=next]'))
            sources.append(dict(url=url, format='html', kind='catalog', matchedCount=len(matches),
                                truncated=partial, search='national', major=opts['major']))
            records.extend(dict(source=0, **record) for record in matches)
        else:
            add(url, 'html', rows, title, full)
        found = list(links(root, url)) if not selection and not national else []
        if len(found) > opts['maxAttachments']:
            partial = True
            warnings.append(dict(code='ATTACHMENT_LIMIT', skipped=len(found) - opts['maxAttachments']))
        for target in found[:opts['maxAttachments']]:
            try:
                final, data = get(target, deadline)
                document(final, data, title)
            except Problem as exc:
                partial = True
                warnings.append(dict(url=target, code=exc.code, message=str(exc), status=exc.status))
                if exc.code in ('TIMEOUT', 'LOGIN_REQUIRED', 'ACCESS_CHALLENGE') or exc.status in (401, 403, 429):
                    break
    remaining(deadline)
    items, used = [], 2
    for record in records[opts['offset']:opts['offset'] + opts['maxItems']]:
        size = len(json.dumps(record, ensure_ascii=False, separators=(',', ':'))) + bool(items)
        if size + used > opts['maxChars']:
            break
        items.append(record)
        used += size
    end = opts['offset'] + len(items)
    result = dict(ok=bool(items), url=url, status=200, mode=opts['mode'], sources=sources, matchedCount=len(records), items=items, warnings=warnings, offset=opts['offset'], truncated=partial or end < len(records) or bool(opts['offset']))
    if selection:
        result['department'] = selection
    if items and end < len(records) and end <= NUMBERS['offset'][2]:
        result['nextOffset'] = end
    if not items:
        if records and opts['offset'] < len(records):
            result['error'] = dict(code='OUTPUT_LIMIT', message='完整记录超过预览预算，请增大 maxChars。')
        elif warnings and not records:
            result['error'] = dict(code='ATTACHMENTS_INCOMPLETE', message='未取得可核实的匹配记录，请查看附件状态。')
        elif national and not records:
            # 官网的三种空结果含义不同，说明必须区分，不能用同一句“未核实”掩盖。
            report = progress.get('extract') or {}
            state = report.get('state')
            if state == 'empty':
                result['error'] = dict(code='NO_RESULT', message='研招网当前明确显示“搜索无结果”，请核对专业全称后重试。')
            elif state == 'absent':
                result['error'] = dict(code='RESULT_UNCONFIRMED', message='页面没有出现可确认的搜索结果区，无法证明查询已生效，请稍后在本机重试一次。')
            elif state == 'cards':
                result['error'] = dict(code='NO_MATCH', message='页面出现%d个专业卡片，但没有可核实的精确匹配记录。' % (report.get('candidates') or 0))
            else:
                result['error'] = dict(code='NO_MATCH', message='已使用官网搜索控件，未核实目标专业的新分类卡片或招生单位记录。')
        else:
            result['error'] = dict(code='NO_MATCH', message='未读取到符合条件的完整记录，页面模板、标题或空表不能证明目标内容。')
    return result


def run(request):
    progress = {}
    try:
        opts = validate(request)
        if national_entry(opts['url']) and opts['mode'] == 'browser':
            progress['stage'] = 'opening'
        result = query(opts, progress)
    except Problem as exc:
        result = dict(ok=False, status=exc.status, items=[], matchedCount=0, error=dict(code=exc.code, message=str(exc)))
    if progress:
        result['nationalSearch'] = progress
    return result
