"""Read JD's returned mobile JSON assignments; never request APIs or evaluate JS."""
import re
from urllib.parse import urljoin, urlsplit


def amount(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    value = str(value).strip()
    return value if re.fullmatch(r"\d+(?:\.\d{1,4})?", value) else ""


def fields(soup, wanted, decode):
    if not wanted:
        return {}
    result = {}
    assignment = re.compile(r"(?:^|[;\n])\s*(?:window\.)?_item(Only|Info)\s*=\s*\(?\s*")
    for script in soup.find_all("script", limit=80):
        raw = script.string or script.get_text()
        if not raw or len(raw) > 8_000_000:
            continue
        for match in assignment.finditer(raw):
            document = decode(raw[match.end():])
            if not isinstance(document, dict):
                continue
            product = document.get("product" if match[1] == "Info" else "item")
            if not isinstance(product, dict) or str(product.get("skuId", "")) != wanted:
                continue
            title = product.get("skuName")
            if isinstance(title, str) and title.strip():
                # _itemInfo carries the full name; _itemOnly can abbreviate it.
                if match[1] == "Info" or not result.get("title"):
                    result["title"] = title.strip()
            details = {}
            for key in ("brandName", "model", "color", "size", "weight", "length", "width", "height"):
                value = product.get(key)
                if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
                    details[key] = str(value).strip()
            extend = product.get("extend")
            features = extend.get("productFeatures") if isinstance(extend, dict) else None
            if isinstance(features, dict) and not details.get("model"):
                model = features.get("model")
                if isinstance(model, str) and model.strip():
                    details["model"] = model.strip()
            if details:
                result.setdefault("attributes", {}).update(details)
            # Preserve login/masking as a field condition, not a fabricated price.
            price_floor = document.get("priceFloor")
            price_object = document.get("price")
            candidates = []
            if isinstance(price_floor, dict):
                candidates.append(price_floor.get("price"))
            if isinstance(price_object, dict):
                candidates.append(price_object.get("p"))
            for value in candidates:
                if amount(value):
                    result["price"] = amount(value)
                    result["priceState"] = "available"
                    break
            common = document.get("commonInfo")
            if not result.get("price") and isinstance(common, dict) and common.get("urgeLogin") is True and common.get("priceLoginText"):
                result["priceState"] = "login_required"
            elif not result.get("price") and any(value not in (None, "") for value in candidates):
                result["priceState"] = "masked"
            image = product.get("imageurl")
            if isinstance(image, str) and image.startswith(("https://", "http://", "//")):
                absolute = urljoin("https://item.m.jd.com/", image)
                if urlsplit(absolute).scheme in ("https", "http"):
                    result["images"] = [absolute]
            result["source"] = "jd-mobile-state"
    return result
