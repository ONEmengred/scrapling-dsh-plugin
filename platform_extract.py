"""公开页面提取：只解析已返回的 DOM/JSON，不发起额外请求或执行页面脚本。

选择器与状态格式可能变化；离线夹具不代表线上访问成功。
"""
from __future__ import annotations

import json
import math
import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

HOSTS = {
    "wechat": ("mp.weixin.qq.com",),
    "weibo": ("weibo.com", "weibo.cn"),
    "zhihu": ("zhihu.com",),
    "xiaohongshu": ("xiaohongshu.com", "xhslink.com", "xhslink.cn"),
    "douyin": ("douyin.com", "iesdouyin.com"),
    "taobao": ("taobao.com", "tmall.com"),
    "jd": ("jd.com", "3.cn"),
}


def platform_for(url):
    host = (urlsplit(url).hostname or "").lower()
    for name, domains in HOSTS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return name
    return None


def clean(value):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return str(value).strip()


def text_html(value):
    document = BeautifulSoup(clean(value), "html.parser")
    for node in document.select("script, style, noscript, template"):
        node.decompose()
    return document.get_text("\n", strip=True)


def first_text(soup, *selectors):
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            value = node.get_text("\n", strip=True)
            if value:
                return value
    return ""


def meta(soup, *names):
    for name in names:
        node = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"itemprop": name})
        if node and clean(node.get("content")):
            return clean(node["content"])
    return ""


def public_images(node, base):
    images = []
    for image in node.select("img")[:200] if node else []:
        value = image.get("data-src") or image.get("src")
        if isinstance(value, str) and value and not value.startswith("data:"):
            absolute = urljoin(base, value)
            if urlsplit(absolute).scheme in ("https", "http") and absolute not in images:
                images.append(absolute)
    return images


def _reject_constant(value):
    raise ValueError("JSON 不支持该数字常量")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON 数字必须为有限值")
    return number


def _json_value(raw):
    # 只解码 JSON 字面量；引号内的 undefined 原文保持不变。
    decoder = json.JSONDecoder(parse_constant=_reject_constant, parse_float=_finite_float)
    raw = raw.strip()
    try:
        return decoder.raw_decode(raw)[0]
    except (ValueError, RecursionError):
        tokens = r'"(?:[^"\\]|\\.)*"|\bundefined\b|,\s*(?=[}\]])'
        def normalize(match):
            token = match[0]
            return "null" if token == "undefined" else "" if token.startswith(",") else token
        raw = re.sub(tokens, normalize, raw)
        try:
            return decoder.raw_decode(raw)[0]
        except (ValueError, RecursionError):
            return None


def documents(soup):
    values = []
    assignments = re.compile(r'(?:window\.)?(?:__INITIAL_STATE__|__INITIAL_DATA__|__NEXT_DATA__|__UNIVERSAL_DATA_FOR_REHYDRATION__|__ICE_APP_CONTEXT__|_ROUTER_DATA|\$render_data)\s*=\s*')
    for script in soup.find_all("script", limit=80):
        raw = script.string or script.get_text()
        if not raw or len(raw) > 8_000_000:
            continue
        script_type = clean(script.get("type")).lower()
        if script_type in ("application/json", "application/ld+json") or script.get("id") in ("js-initialData", "__NEXT_DATA__", "RENDER_DATA", "__UNIVERSAL_DATA_FOR_REHYDRATION__"):
            parsed = _json_value(unquote(raw) if script.get("id") == "RENDER_DATA" else raw)
            if parsed is not None:
                values.append(parsed)
        for match in assignments.finditer(raw):
            parsed = _json_value(raw[match.end():])
            if parsed is not None:
                values.append(parsed)
    return values


def objects(values, *, skip_branch=None):
    ignored = {"tccConfig", "abTest", "sdkSettings"}
    priority = {"entities", "answers", "articles", "note", "noteDetailMap", "aweme_detail", "awemeDetails", "aweme", "awemeInfo", "itemInfo", "itemStruct"}
    stack = list(reversed(values))
    remaining = 12000
    while stack and remaining:
        remaining -= 1
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            entries = [(key, value) for key, value in node.items()
                       if key not in ignored and isinstance(value, (dict, list))
                       and not (skip_branch and skip_branch(node, key))]
            entries.sort(key=lambda item: 0 if item[0] in priority or "video" in item[0].lower() else 1)
            stack.extend(value for _, value in reversed(entries))
        elif isinstance(node, list):
            stack.extend(value for value in reversed(node) if isinstance(value, (dict, list)))


def author_name(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return clean(value.get("name") or value.get("nickname") or value.get("screen_name") or value.get("nickName"))
    return ""


def parse_douyin_work_url(url, *, allow_short=False):
    """返回作品 ID；允许的短链返回空串，不支持的 URL 返回 None。"""
    if not isinstance(url, str) or not url or len(url) > 4096 or any(c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in url):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if parsed.scheme != "https" or parsed.port not in (None, 443) or parsed.username is not None or parsed.password is not None or "#" in url:
            return None
        # 查询参数不能替短链声明作品，也不能覆盖作品路径中的 ID。
        overrides = [value for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
                     if key.casefold().replace("_", "") in {"modalid", "awemeid", "itemid", "videoid", "noteid"} for value in values]
        if host == "v.douyin.com":
            return "" if allow_short and not overrides and re.fullmatch(r"/[A-Za-z0-9_-]{3,100}/?", parsed.path) else None
        if host not in {"douyin.com", "www.douyin.com", "iesdouyin.com", "www.iesdouyin.com"}:
            return None
        matched = re.fullmatch(r"/(?:share/)?(?:video|note)/([0-9]{1,32})/?", parsed.path)
        if matched and all(value == matched[1] for value in overrides):
            return matched[1]
    except ValueError:
        pass
    return None


def target_id(name, url):
    parsed = urlsplit(url)
    patterns = {
        "zhihu": r'/(?:answer|p)/(\d+)',
        "xiaohongshu": r'/(?:explore|discovery/item)/([a-zA-Z0-9]+)',
        "douyin": r'/(?:video|note)/(\d+)',
        "weibo": r'/(?:detail|status)/(\w+)(?:/|$)|^/\d+/(\w+)/?$',
        "jd": r'/(\d+)\.html',
    }
    match = re.search(patterns.get(name, r'(?!)'), parsed.path)
    if match:
        return next((part for part in match.groups() if part), "")
    keys = {"taobao": ("id",), "jd": ("wareId", "sku", "skuId"), "douyin": ("modal_id",)}.get(name, ())
    query = parse_qs(parsed.query)
    return next((query[key][0] for key in keys if query.get(key) and re.fullmatch(r"[0-9]+", query[key][0])), "")


def page_identities(name, soup, base):
    markers = [meta(soup, "og:url")]
    markers.extend(node["href"] for node in soup.select("link[rel='canonical'][href]"))
    return {target_id(name, urljoin(base, marker)) for marker in markers
            if marker and platform_for(urljoin(base, marker)) == name}


def has_content(data):
    if data.get("kind") != "product":
        return bool(data.get("text"))
    from product_extract import amount
    details = data.get("attributes") or (data.get("description") if data.get("descriptionSource") in ("product-dom", "jsonld-product") else "")
    return bool(data.get("title") and data.get("titleSource") in ("product-dom", "jd-mobile-state", "jsonld-product") and (amount(data.get("price")) or details))


def extract_fields(name, soup, url, requested_url):
    data = {"kind": "product" if name in ("taobao", "jd") else "video" if name == "douyin" else "article", "id": target_id(name, requested_url) or target_id(name, url)}
    if name == "wechat":
        content = soup.select_one("#js_content")
        data.update(title=first_text(soup, "#activity-name", ".rich_media_title"), author=first_text(soup, "#js_author_name") or meta(soup, "author", "og:article:author"), account=first_text(soup, "#js_name", ".rich_media_meta_nickname"), text=content.get_text("\n", strip=True) if content else "", images=public_images(content, url), source="wechat-dom")
        published = first_text(soup, "#publish_time")
        if not published:
            for script in soup.find_all("script", limit=80):
                match = re.search(r'''\b(?:var\s+)?(?:publish_time|ct)\s*=\s*['"](\d{10})['"]''', script.string or "")
                if match:
                    published = match[1]
                    break
        data["publishedAt"] = published
    elif name == "weibo":
        card = soup.select_one("main > section:first-of-type") or soup
        # URL 本身不能从信息流确定正文；DOM 回退必须有明确的页面或卡片 ID。
        identities = {clean(card.get(key)) for key in ("mid", "data-mid", "data-id", "data-mblogid")}
        identities.add(target_id(name, meta(soup, "og:url")))
        canonical = soup.select_one("link[rel='canonical'][href]")
        if canonical:
            identities.add(target_id(name, canonical["href"]))
        content = card.select_one("[class*='__htmlText'], .weibo-text, .WB_text, .detail_wbtext_4CRf9") if data["id"] and data["id"] in identities else None
        data.update(author=first_text(card, "[class*='__name']", ".m-text-cut h3", ".WB_info a", "a.username") if content else "", text=content.get_text("\n", strip=True) if content else "", images=public_images(content, url), source="weibo-dom" if content else "")
    elif name == "zhihu":
        wanted = data["id"]
        card = None
        for candidate in soup.select(".AnswerItem"):
            identities = {clean(candidate.get(key)) for key in ("name", "data-answerid", "data-answer-id", "data-id")}
            zop = _json_value(candidate.get("data-zop", ""))
            if isinstance(zop, dict):
                identities.add(clean(zop.get("itemId")))
            for marker in candidate.select("meta[itemprop='url'][content], a[itemprop='url'][href]"):
                identities.add(target_id(name, marker.get("content") or marker.get("href")))
            if wanted and wanted in identities:
                card = candidate
                break
        if not card and "/p/" in urlsplit(requested_url).path:
            canonical = soup.select_one("link[rel='canonical'][href]")
            identity = target_id(name, canonical["href"] if canonical else meta(soup, "og:url"))
            if wanted and identity == wanted:
                card = soup.select_one("article, .Post-Main")
        content = card.select_one(".RichContent-inner .RichText, .Post-RichText, .RichText") if card else None
        data.update(title=first_text(soup, ".QuestionHeader-title", ".Post-Title"), author=first_text(card, ".AuthorInfo-name") if card else "", text=content.get_text("\n", strip=True) if content else "", images=public_images(content, url), source="zhihu-dom" if content else "")
    elif name == "xiaohongshu":
        content = soup.select_one("#detail-desc")
        identities = page_identities(name, soup, url)
        if content:
            identities.add(clean(content.get("data-note-id")))
        if data["id"] and data["id"] in identities and content:
            data.update(title=first_text(soup, "#detail-title"), author=first_text(soup, ".author-wrapper .username"), text=content.get_text("\n", strip=True), source="xiaohongshu-dom")
    elif name == "douyin":
        # 部分公开视频在 aweme 为空时仍以 h1 展示完整说明。
        # 必须匹配目标 canonical/OG 标识、唯一标题及页面 title。
        headings = soup.select("h1")
        if data["id"] and data["id"] in page_identities(name, soup, url) and len(headings) == 1:
            caption = headings[0].get_text("", strip=False).strip()
            page_caption = re.sub(r"\s*[-–—]\s*抖音\s*$", "", first_text(soup, "title"))
            if caption and re.sub(r"\s+", "", caption) == re.sub(r"\s+", "", page_caption):
                data.update(text=caption, source="douyin-dom")
    elif name in ("taobao", "jd"):
        from product_extract import amount
        if data["id"] and data["id"] in page_identities(name, soup, url):
            price_node = soup.select_one(".p-price .price, [itemprop='price']")
            price = clean(price_node.get("content") or price_node.get_text(strip=True)) if price_node else ""
            price = amount(re.sub(r"^[￥¥]\s*", "", price))
            description = first_text(soup, "#parameter2", ".attributes-list")
            data.update(title=first_text(soup, ".sku-name", ".tb-main-title", ".ItemHeader--mainTitle", "[itemprop='name']"), price=price, currency=meta(soup, "product:price:currency", "priceCurrency"), description=description)
            if data.get("title"):
                data["titleSource"] = "product-dom"
            if description:
                data["descriptionSource"] = "product-dom"
            if price or description:
                data["source"] = "product-dom"

    wanted = data.get("id")
    if name == "jd":
        from product_extract import fields as jd_fields
        jd_data = jd_fields(soup, wanted, _json_value)
        data.update(jd_data)
        if jd_data.get("title"):
            data["titleSource"] = "jd-mobile-state"
    nodes = list(objects(documents(soup)))
    # URL 含稳定 ID 时，只选择该目标对象。
    for node in nodes if wanted else []:
        matched = False
        if name == "xiaohongshu" and "desc" in node and ("noteId" in node or "note_id" in node):
            identity = clean(node.get("noteId") or node.get("note_id"))
            if identity == wanted:
                data.update(id=identity, title=clean(node.get("title")), text=clean(node.get("desc")), author=author_name(node.get("user")), publishedAt=node.get("time"), source="xiaohongshu-state")
                matched = True
        elif name == "douyin" and ("aweme_id" in node or "awemeId" in node) and "desc" in node:
            identity = clean(node.get("aweme_id") or node.get("awemeId"))
            if identity == wanted:
                data.update(id=identity, text=clean(node.get("desc")), author=author_name(node.get("author")), publishedAt=node.get("create_time"), source="douyin-state")
                matched = True
        elif name == "weibo" and ("text" in node or "text_raw" in node) and "user" in node:
            ids = [clean(node.get(key)) for key in ("id", "idstr", "mblogid", "bid")]
            if wanted in ids:
                data.update(id=wanted, text=text_html(node.get("text_raw") or node.get("text")), author=author_name(node.get("user")), publishedAt=node.get("created_at"), source="weibo-state")
                matched = True
        elif name == "zhihu" and "content" in node and isinstance(node.get("author"), dict):
            if clean(node.get("id")) == wanted:
                data.update(text=text_html(node.get("content")), author=author_name(node.get("author")), publishedAt=node.get("createdTime") or node.get("created"), source="zhihu-state")
                matched = True
        if matched:
            break

    # JSON-LD 的 description 是元数据，不能代替缺失的正文。
    types = ("Product",) if name in ("jd", "taobao") else ("Article", "NewsArticle", "BlogPosting", "VideoObject", "SocialMediaPosting")
    for node in nodes:
        node_type = node.get("@type", [])
        if isinstance(node_type, str):
            node_type = [node_type]
        if not isinstance(node_type, list) or not set(types).intersection(value for value in node_type if isinstance(value, str)):
            continue
        identities = set()
        for key in ("url", "@id", "mainEntityOfPage"):
            marker = node.get(key)
            if isinstance(marker, dict):
                marker = marker.get("@id") or marker.get("url")
            identity = target_id(name, clean(marker))
            if identity:
                identities.add(identity)
        if name in ("jd", "taobao"):
            identities.update(clean(node.get(key)) for key in ("sku", "productID") if clean(node.get(key)))
        if wanted and identities and wanted not in identities:
            continue
        linked = bool(wanted and wanted in identities)
        known_content = has_content(data)
        if (name in ("jd", "taobao") and not linked) or (not linked and not known_content):
            continue
        for key, value in (("title", node.get("headline") or node.get("name")), ("author", author_name(node.get("author"))), ("publishedAt", node.get("datePublished")), ("description", node.get("description"))):
            if not data.get(key) and clean(value):
                data[key] = clean(value)
                if key == "title" and name in ("jd", "taobao"):
                    data["titleSource"] = "jsonld-product"
                if key == "description" and linked and name in ("jd", "taobao"):
                    data["descriptionSource"] = "jsonld-product"
        if linked and data.get("kind") != "product" and not data.get("text") and clean(node.get("articleBody")):
            data["text"] = text_html(node["articleBody"])
            data["source"] = "jsonld-articleBody"
        if name in ("jd", "taobao") and linked:
            offer = node.get("offers")
            if isinstance(offer, list):
                offer = next((value for value in offer if isinstance(value, dict)), {})
            if isinstance(offer, dict):
                from product_extract import amount
                for key in ("price", "priceCurrency", "availability"):
                    value = amount(offer.get(key)) if key == "price" else clean(offer.get(key))
                    if value:
                        data[{"priceCurrency": "currency"}.get(key, key)] = value
            if not data.get("id"):
                data["id"] = clean(node.get("sku") or node.get("productID"))
            data["source"] = "jsonld-product"
        break
    if not data.get("title"):
        data["title"] = meta(soup, "og:title", "twitter:title")
    if not data.get("description"):
        data["description"] = meta(soup, "og:description", "description")
    if not data.get("images"):
        image = meta(soup, "og:image", "twitter:image")
        if image and urlsplit(urljoin(url, image)).scheme in ("https", "http"):
            data["images"] = [urljoin(url, image)]
    return {key: value for key, value in data.items() if value not in (None, "", [])}


def page_obstacle(name, soup, final_url, status, short_text):
    """仅根据响应状态和页面障碍标记分类，不依赖提取到的作品数据。"""
    try:
        parsed = urlsplit(final_url)
    except (ValueError, TypeError):
        parsed = urlsplit("")
    host = (parsed.hostname or "").lower()
    page_title = first_text(soup, "title")
    state, reason = "", ""
    login_hosts = ("login.taobao.com", "login.m.taobao.com", "login.tmall.com", "passport.jd.com", "passport.weibo.com", "passport.weibo.cn")
    taobao_login = name == "taobao" and any(re.search(r'''\bwindow\._config_\s*=\s*\{[\s\S]{0,2000}?["']?action["']?\s*:\s*['"]login['"]''', script.string or script.get_text()) for script in soup.find_all("script", limit=80))
    # 登录按钮也会出现在公开作品页。只把明确要求登录才能查看的提示或登录表单当作障碍。
    douyin_login = name == "douyin" and (
        re.fullmatch(r"(?:抖音\s*[-_·]?\s*)?(?:登录|账号登录|扫码登录|登录抖音)(?:\s*[-_·]\s*抖音)?", page_title)
        or re.search(r"(?:请先|需要|必须)登录(?:抖音)?(?:后|才|方可|以)[^。\n]{0,12}(?:查看|观看|浏览)|登录后(?:才可|方可|才能|即可)?(?:查看|观看|浏览)(?:该|此|本|完整|当前)?(?:作品|视频|内容|图文|图集)", short_text)
        or soup.select_one('form input[type="password" i], form[action*="/login" i]')
    )
    if host in login_hosts or re.search(r'/(?:login|signin|passport)(?:/|$)', parsed.path, re.I) or taobao_login or douyin_login:
        state, reason = "login_required", "网站返回登录页或明确的登录动作。"
    elif status in (401, 407):
        state, reason = "login_required", "服务器要求身份验证。"
    elif status in (403, 429) or (name == "douyin" and re.search(r"^(?:访问被拒绝|拒绝访问|Access Denied|Forbidden)(?:\s*[-_·]\s*抖音)?$", page_title, re.I)):
        state, reason = "access_denied", "服务器拒绝请求或触发访问频率限制。"
    elif re.search(r'/(?:captcha|challenge|verify)(?:/|$)', parsed.path, re.I) or re.search(r'^(?:安全验证|访问验证|Security Verification|Just a moment\.\.\.)$', page_title, re.I) or re.search(r'环境异常[\s\S]{0,60}完成验证|请完成安全验证|请通过验证|访问过于频繁|验证即将开始', short_text):
        state, reason = "challenge", "响应是验证页面，未获得目标内容。"
    elif status >= 400 or re.search(r'/(?:404|website-login/error)(?:/|$)', parsed.path) or re.search(r'笔记不存在|内容已删除|内容不存在|页面不存在|当前内容无法展示|当前笔记暂时无法浏览', short_text):
        state, reason = "unavailable", "本次响应中目标内容不可用。"
        if name == "xiaohongshu" and parse_qs(parsed.query).get("error_code") == ["300031"]:
            reason = "小红书返回业务错误 300031，未提供目标笔记；该响应不能证明笔记已删除，也不代表正文解析成功。"
    return state, reason


def analyze_platform(html, requested_url, final_url, status):
    name = platform_for(requested_url) or platform_for(final_url)
    if not name:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("style, noscript, template"):
        node.decompose()
    visible = soup.get_text("\n", strip=True)
    data = extract_fields(name, soup, final_url, requested_url)
    short_text = visible[:2000] if len(visible) < 2500 and not has_content(data) else ""
    state, reason = page_obstacle(name, soup, final_url, status, short_text)
    if state:
        data = {}
    if not state:
        if has_content(data):
            state = "content"
        elif data.get("title") or data.get("description"):
            state, reason = "metadata_only", "只返回了页面元数据，缺少目标正文。"
        elif name in ("douyin", "taobao", "jd") and (soup.find("script") or "高版本浏览器" in visible):
            state, reason = "shell_only", "响应仅包含应用外壳，没有目标内容字段。"
        else:
            state, reason = "empty", "未找到受支持的文章、帖子、视频说明或商品字段。"
    return {"name": name, "state": state, "reason": reason, "data": data}
