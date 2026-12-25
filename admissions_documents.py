"""研招附件只在内存中解析。保留页码、工作表序号和行号，不计算公式或访问外部链接。"""
from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile
import re
import math
import time

from admissions_deps import load

MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 12000
MAX_COLS = 64
MAX_TEXT = 1_500_000


class Problem(Exception):
    def __init__(self, code, message, status=None):
        super().__init__(message)
        self.code, self.status = code, status


def health():
    try:
        load()
        import pypdf, openpyxl, xlrd, defusedxml, et_xmlfile
        try:
            import pypdfium2
            from douyin_images import ocr_health
            engine = ocr_health()
            scan = dict(available=engine['available'], renderer=str(pypdfium2.PYPDFIUM_INFO),
                        engine=engine['engine'], version=engine['version'], liveTested=False)
        except Exception:
            scan = dict(available=False, liveTested=False, hint='请在配置的 Python 中安装 requirements-ocr.txt。')
        return dict(available=True, pdf=pypdf.__version__, xlsx=openpyxl.__version__, xls=xlrd.__version__, pdfOcr=scan, liveTested=False)
    except Exception:
        return dict(available=False, hint='请检查本地安装包内的研招解析依赖及校验值。')


def identify(data):
    if data.startswith(b'%PDF-'):
        return 'pdf'
    if data.startswith(b'PK\x03\x04'):
        return 'xlsx'
    if data.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
        return 'xls'
    return None


def guard_xlsx(data):
    with ZipFile(BytesIO(data)) as archive:
        parts = archive.infolist()
        if 'xl/workbook.xml' not in archive.namelist():
            raise Problem('INVALID_DOCUMENT', '没有找到 Excel 工作簿。')
        if len(parts) > 1600 or sum(p.file_size for p in parts) > 48 * 1024**2:
            raise Problem('DOCUMENT_LIMIT', '工作簿解压总量或条目数超过限制。')
        for part in parts:
            if part.file_size > 20 * 1024**2 or part.flag_bits & 1 or part.filename.lower().endswith('vbaproject.bin'):
                raise Problem('UNSUPPORTED_DOCUMENT', '不支持带宏、加密或单个条目过大的工作簿。')


def sheets(data, kind):
    if kind == 'xlsx':
        import openpyxl
        guard_xlsx(data)
        book = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            for number, sheet in enumerate(book.worksheets, 1):
                if sheet.sheet_state != 'visible':
                    continue
                # 忽略可能失真的工作表维度声明，实际迭代另有行列和字符上限。
                sheet.reset_dimensions()
                yield number, sheet.iter_rows(max_col=MAX_COLS + 1, values_only=True)
        finally:
            book.close()
    else:
        import xlrd
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            for index in range(book.nsheets):
                sheet = book.sheet_by_index(index)
                if not sheet.visibility:
                    yield index + 1, (sheet.row_values(i, 0, MAX_COLS + 1) for i in range(sheet.nrows))
                book.unload_sheet(index)
        finally:
            book.release_resources()


def cell(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return ' '.join(str(value).split())


class PdfOcr:
    """整次查询共用模型、时间和页数预算，逐页渲染，离开时释放位图。"""
    def __init__(self, mode, pages, deadline):
        self.mode, self.pages, self.deadline = mode, pages, deadline
        self.engine = None

    def check(self):
        if time.monotonic() >= self.deadline:
            raise Problem('TIMEOUT', '扫描识别已达到查询总时限。')

    def read(self, data, number):
        self.check()
        if self.pages < 1:
            raise Problem('OCR_PAGE_LIMIT', '已达到本次查询的 OCR 页数上限。')
        self.pages -= 1
        try:
            import pypdfium2 as pdfium
            from douyin_images import make_engine, ocr_image
            if self.engine is None:
                self.engine = make_engine()
            self.check()
            with pdfium.PdfDocument(data) as pdf:
                page = pdf[number - 1]
                try:
                    w, h = page.get_size()
                    if not all(math.isfinite(x) and 1 <= x <= 14400 for x in (w, h)):
                        raise Problem('DOCUMENT_LIMIT', 'PDF 页面尺寸超出安全范围。')
                    scale = min(3.0, 2400 / max(w, h), math.sqrt(4_000_000 / (w * h)))
                    bitmap = page.render(scale=scale, draw_annots=False)
                    try:
                        with bitmap.to_pil().convert('RGB') as image:
                            self.check()
                            result = ocr_image(self.engine, image)
                            self.check()
                            return result
                    finally:
                        bitmap.close()
                finally:
                    page.close()
        except Problem:
            raise
        except ImportError:
            raise Problem('OCR_MISSING', '请在配置的 Python 中安装 requirements-ocr.txt 后识别扫描件。') from None
        except Exception:
            raise Problem('OCR_FAILED', '本地扫描件渲染或识别失败，未返回原始异常。') from None


def parse(data, *, ocr=None, report=None):
    """输出只供字段识别使用，禁止将原始行、考号或工作表名直接返回给调用方。"""
    if len(data) > MAX_BYTES:
        raise Problem('DOCUMENT_LIMIT', '附件超过 12 MiB。')
    kind = identify(data)
    if not kind:
        raise Problem('UNSUPPORTED_DOCUMENT', '未检测到 PDF、XLSX 或 XLS 文件头。')
    rows, size, truncated = [], 0, False
    try:
        load()
        if kind == 'pdf':
            from pypdf import PdfReader
            pdf = PdfReader(BytesIO(data), strict=False)
            if pdf.is_encrypted:
                raise Problem('ENCRYPTED_DOCUMENT', 'PDF 需要授权，不尝试解密。')
            truncated = len(pdf.pages) > 60
            if report is None:
                report = {}
            report.update(pageCount=len(pdf.pages), textPages=[], ocrPages=[], skippedPages=[])
            for page_no in range(1, min(60, len(pdf.pages)) + 1):
                page = pdf.pages[page_no - 1]
                if ocr:
                    ocr.check()
                force = bool(ocr and ocr.mode == 'force')
                # 强制识别无需解析文字层，避免原件损坏的文字映射阻断图像渲染。
                text = '' if force else (page.extract_text() or '')
                images = not force and len(text.strip()) < 24 and bool(len(page.images))
                scan = force or bool(ocr and ocr.mode == 'auto' and images)
                lines = []
                if scan:
                    try:
                        result = ocr.read(data, page_no)
                        lines = result['lines']
                        report['ocrPages'].append(dict(page=page_no, lines=len(lines), width=result['ocrWidth'], height=result['ocrHeight'], truncated=result['truncated']))
                        truncated |= result['truncated']
                        if not lines:
                            raise Problem('OCR_NO_TEXT', '该页未识别到文字。')
                    except Problem as exc:
                        if exc.code == 'TIMEOUT':
                            raise
                        report['skippedPages'].append(dict(page=page_no, code=exc.code))
                        truncated = True
                        if ocr.mode == 'force':
                            continue
                elif images:
                    report['skippedPages'].append(dict(page=page_no, code='OCR_DISABLED'))
                    truncated = True
                if not lines and text.strip():
                    report['textPages'].append(page_no)
                if not lines:
                    lines = [{'text': value} for value in text.splitlines()]
                size += sum(len(entry['text']) for entry in lines)
                if size > MAX_TEXT:
                    raise Problem('DOCUMENT_LIMIT', 'PDF 文字量超过限制。')
                for line_no, entry in enumerate(lines, 1):
                    line = entry['text']
                    if line.strip():
                        if len(rows) >= MAX_ROWS:
                            truncated = True
                            break
                        location = dict(page=page_no, line=line_no)
                        if 'confidence' in entry:
                            location.update(method='ocr', confidence=entry['confidence'], box=entry['box'])
                        rows.append((location, [cell(line)]))
                if len(rows) >= MAX_ROWS:
                    truncated |= page_no < len(pdf.pages)
                    break
            if not rows:
                if report['skippedPages']:
                    code = report['skippedPages'][0]['code']
                    if code != 'OCR_DISABLED':
                        raise Problem(code, '没有取得可用的 PDF 正文，请核对识别依赖、页数限制和原件清晰度。')
                raise Problem('NO_TEXT_LAYER', '所读 PDF 页没有可用文字，请检查是否为空白或是否需要启用 OCR。')
        else:
            seen = 0
            for sheet_no, values in sheets(data, kind):
                if sheet_no > 16:
                    truncated = True
                    break
                for line_no, raw in enumerate(values, 1):
                    seen += 1
                    if seen > MAX_ROWS:
                        truncated = True
                        break
                    if len(raw) > MAX_COLS and raw[MAX_COLS] is not None:
                        truncated = True
                    line = [cell(v) for v in raw[:MAX_COLS]]
                    while line and not line[-1]:
                        line.pop()
                    if line:
                        size += sum(map(len, line))
                        if size > MAX_TEXT:
                            raise Problem('DOCUMENT_LIMIT', '表格文字量超过限制。')
                        rows.append(({'sheet': sheet_no, 'row': line_no}, line))
                if seen > MAX_ROWS:
                    break
        return kind, rows, truncated
    except Problem:
        raise
    except ImportError:
        raise Problem('DEPENDENCY_MISSING', '附件解析库不可用或校验失败。') from None
    except Exception:
        raise Problem('INVALID_DOCUMENT', '附件损坏、加密或格式不受支持，已省略原始错误。') from None
