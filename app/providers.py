"""AI providers with fallback, and web access through Tavily or Firecrawl."""
import ipaddress, json, os, re, socket
from urllib.parse import urlparse
import httpx
from . import db, security

LLM_TYPES = {"anthropic": "https://api.anthropic.com", "openai": "https://api.openai.com/v1"}
WEB_TYPES = {"tavily": "https://api.tavily.com", "firecrawl": "https://api.firecrawl.dev/v2"}


class ProviderError(Exception):
    pass


def check_base_url(url: str):
    """Custom AI endpoints must be public https, so the server can't be aimed at itself."""
    u = urlparse(url)
    if os.environ.get("ALLOW_PRIVATE_LLM") == "1":
        return
    if u.scheme != "https" or not u.hostname or u.username:
        raise ProviderError("The base URL must be a plain https:// address.")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443)
    except OSError:
        raise ProviderError("That base URL's host could not be found.")
    if any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise ProviderError("The base URL points to a private address.")


def _post(url, headers, body, timeout=300):
    try:
        r = httpx.post(url, headers=headers, json=body, timeout=timeout)
    except httpx.HTTPError as e:
        raise ProviderError(f"connection failed ({type(e).__name__})")
    if r.status_code != 200:
        raise ProviderError(f"HTTP {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except ValueError:
        raise ProviderError("the reply was not JSON")


def call_one(p, prompt: str) -> str:
    key = security.decrypt(p["key_enc"])
    if p["base_url"]:
        check_base_url(p["base_url"])
    base = (p["base_url"] or LLM_TYPES[p["type"]]).rstrip("/")
    msg = [{"role": "user", "content": prompt}]
    try:
        if p["type"] == "anthropic":
            j = _post(base + "/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"},
                      {"model": p["model"], "max_tokens": 20000, "messages": msg})
            text = "".join(b.get("text", "") for b in j["content"] if b.get("type") == "text")
        else:
            j = _post(base + "/chat/completions", {"Authorization": "Bearer " + key},
                      {"model": p["model"], "messages": msg})
            text = j["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("unexpected reply format")
    if not text:
        raise ProviderError("empty reply")
    return text


def parse_json(text: str) -> dict:
    a, b = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[a:b + 1], strict=False)
    except ValueError:
        raise ProviderError("the model did not return valid JSON")
    if not isinstance(data, dict):
        raise ProviderError("the model did not return valid JSON")
    return data


def llm_json(user_id: int, prompt: str, required=()):
    """Try each enabled AI provider in priority order until one gives a usable answer."""
    rows = db.q("SELECT * FROM providers WHERE user_id=%s AND enabled AND type = ANY(%s) ORDER BY priority,id",
                user_id, list(LLM_TYPES))
    if not rows:
        raise ProviderError("No AI key yet. Add one under Settings.")
    errors = []
    for p in rows:
        try:
            data = parse_json(call_one(p, prompt))
            if any(not isinstance(data.get(k), str) or not data[k].strip() for k in required):
                raise ProviderError("the reply was missing parts")
            return data, p["label"], errors
        except (ProviderError, ValueError) as e:
            errors.append(f"{p['label']}: {e}")
        except Exception as e:                        # a bad key or URL must not stop the fallback
            errors.append(f"{p['label']}: {type(e).__name__}")
    raise ProviderError("Every AI provider failed. " + " | ".join(errors))


def _web(p, action, value):
    key = security.decrypt(p["key_enc"])
    auth = {"Authorization": "Bearer " + key}
    base = WEB_TYPES[p["type"]]
    if p["type"] == "tavily":
        if action == "read":
            j = _post(base + "/extract", auth, {"urls": [value]}, 60)
            text = "\n".join(x.get("raw_content") or "" for x in j.get("results", []))
        else:
            j = _post(base + "/search", auth, {"query": value, "max_results": 5}, 60)
            text = "\n\n".join(f"{x.get('title')} ({x.get('url')})\n{x.get('content')}" for x in j.get("results", []))
    else:
        if action == "read":
            j = _post(base + "/scrape", auth, {"url": value, "formats": ["markdown"]}, 90)
            text = (j.get("data") or {}).get("markdown") or ""
        else:
            j = _post(base + "/search", auth, {"query": value, "limit": 5}, 60)
            text = "\n\n".join(f"{x.get('title')} ({x.get('url')})\n{x.get('description')}"
                               for x in (j.get("data") or {}).get("web", []))
    if len(text.strip()) < 80:
        raise ProviderError("nothing readable came back")
    return text.strip()


def web(user_id: int, action: str, value: str) -> str:
    if action == "read" and not re.match(r"^https?://[^\s]+$", value):
        raise ProviderError("That doesn't look like a web link.")
    rows = db.q("SELECT * FROM providers WHERE user_id=%s AND enabled AND type = ANY(%s) ORDER BY priority,id",
                user_id, list(WEB_TYPES))
    if not rows:
        raise ProviderError("No web access key yet. Add Tavily or Firecrawl under Settings.")
    errors = []
    for p in rows:
        try:
            return _web(p, action, value)
        except Exception as e:
            errors.append(f"{p['label']}: {e if isinstance(e, ProviderError) else type(e).__name__}")
    raise ProviderError("Couldn't get that from the web. " + " | ".join(errors))
