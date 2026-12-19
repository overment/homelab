"""Turn approved UTF-8 bytes into evidence. Never pass a locator to a reader."""

import hashlib
import json
import re
from urllib.parse import urljoin

from lxml import etree


ATOM = "{http://www.w3.org/2005/Atom}"
XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
DC_DATE = "{http://purl.org/dc/elements/1.1/}date"
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | set("article blockquote br div header li p pre section td tr".split())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def resolve(base, href):
    if not href or not href.strip() or not href.isprintable():
        return None
    try:
        return urljoin(base, href.strip()).split("#", 1)[0]
    except ValueError:
        return None


def xml_base(node, origin, fallback=None):
    # Combining relative bases before applying the feed URL can turn //host into a path.
    bases = []
    while node is not None:
        value = node.get(XML_BASE)
        if value is not None:
            bases.append(value)
        node = node.getparent()
    if not bases:
        return fallback or origin
    for value in reversed(bases):
        origin = urljoin(origin, value)
    return origin


def locator(url):
    """Emit only the public HTTPS subset of source_ref."""
    if not url:
        return None
    url = url.split("?", 1)[0]
    if (len(url) <= 512 and re.fullmatch(r"https://[a-z0-9.-]+(?:/[A-Za-z0-9._~-]+)*/?", url)
            and not any(part in (".", "..") for part in url.split("/"))):
        return url
    return None


class NoResources(etree.Resolver):
    def resolve(self, url, public_id, context):
        raise ValueError("external resource")


def parse(data, parser):
    parser.resolvers.add(NoResources())
    return etree.fromstring(data, parser)


def html(data):
    return parse(data, etree.HTMLParser(encoding="utf-8", no_network=True, remove_comments=True))


def text(node):
    return None if node is None else " ".join("".join(node.itertext()).split())


def clean(root):
    etree.strip_elements(root, "script", "style", "template", "noscript", "iframe", "svg",
                         "nav", "aside", "footer", "form", with_tail=False)
    for node in root.xpath('.//*[@hidden or @aria-hidden="true"]'):
        node.clear(keep_tail=True)
        node.tag = "span"  # Do not select a hidden article or heading as the first one.


def body_lines(root, *, skip=()):
    parts = []
    walk = etree.iterwalk(root, events=("start", "end"))
    for event, node in walk:
        if node.tag in BLOCKS:
            parts.append("\n")
        if event == "start":
            if node.tag in skip:
                walk.skip_subtree()  # The end event still gives us the following text.
            else:
                parts.append(node.text or "")
        elif node is not root:
            parts.append(node.tail or "")
    lines = (" ".join(line.split()) for line in "".join(parts).splitlines())
    return filter(None, lines)


def readable(root, base, *, xml_origin=None):
    links = {}
    for anchor in root.iter("a"):
        anchor_base = xml_base(anchor, xml_origin, base) if xml_origin else base
        url = locator(resolve(anchor_base, anchor.get("href")))
        if url:
            links[url] = None
            if len(links) > 1024:
                raise ValueError
    return "\n".join(body_lines(root)), list(links)


def record(origin, url, title, date, content, links, fields, native_id=None):
    if native_id and native_id.strip():
        identity = native_id
    elif url:
        # Hash the resolved URL even when the output locator omits part or all of it.
        fields["idField"], identity = "url", url
    else:
        fields["idField"], identity = "fields", [title, date, content, links]
    key = [origin, fields["idField"], identity]
    return {"id": digest(json.dumps(key).encode()), "sourceUrl": locator(url), "title": title,
            "sourceDate": date, "content": content, "links": links, "provenance": fields}


def first(entry, *tags):
    for tag in tags:
        node = entry.find(tag)
        if node is not None:
            return node
    return None


def field(node):
    return etree.QName(node).localname if node is not None else None


def article(data, origin):
    root = html(data)
    if root is None:
        raise ValueError
    scripts = root.find(".//script") is not None
    clean(root)
    base_tag = root.find(".//base[@href]")
    href = base_tag.get("href").strip() if base_tag is not None else ""
    base = resolve(origin, href) if href else origin
    body = first(root, ".//article", ".//main", "body")
    if body is not None and body.tag == "body":
        etree.strip_elements(body, "header", with_tail=False)

    if scripts:
        placeholder = re.compile(r"(?:loading(?: (?:article|content|page))?|please wait|"
                                 r"(?:you need to |please )?enable javascript.*)[.… ]*", re.I)
        lines = body_lines(body, skip=HEADINGS | {"header", "time"}) if body is not None else ()
        if all(placeholder.fullmatch(line) for line in lines):
            return {"status": "needs-render", "escalation": "firecrawl", "records": []}
    if body is None:
        raise ValueError
    content, links = readable(body, base)
    if not content:
        raise ValueError
    title = root.find(".//title")
    if title is None:
        title = body.find(".//h1")
    published = root.find('.//meta[@property="article:published_time"][@content]')
    if published is not None:
        date, date_field = published.get("content"), "article:published_time"
    else:
        time = body.find(".//time[@datetime]")
        date = time.get("datetime") if time is not None else None
        date_field = "time" if date is not None else None
    fields = {"position": 1, "titleField": field(title), "dateField": date_field, "contentField": body.tag}
    item = record(origin, origin, text(title), date, content, links, fields)
    return {"status": "ok", "records": [item]}


def feed_text(node, atom, origin, item_url=None):
    if node is None or (atom and "src" in node.attrib):
        return None, []
    kind = node.get("type", "text") if atom else "html"
    if kind in ("text", "text/plain"):
        return text(node), []
    xml = kind in ("xhtml", "application/xhtml+xml") or (not atom and len(node) > 0)
    if xml:
        for child in node.iter():
            child.tag = etree.QName(child).localname
        root = node
        base = item_url or origin
    elif kind in ("html", "text/html"):
        if not node.text or not node.text.strip():
            return "", []
        # Escaped HTML loses its XML ancestors. XHTML anchors retain their own bases.
        base = xml_base(node, origin, item_url)
        root = html(node.text.encode())
    else:
        return None, []
    if root is None:
        return "", []
    clean(root)
    return readable(root, base, xml_origin=origin if xml else None)


def feed_entry(entry, atom, origin, position):
    uid = entry.find(ATOM + "id" if atom else "guid")
    # Native IDs are opaque. Display whitespace normalization would merge distinct items.
    native_id = "".join(uid.itertext()) if uid is not None else None
    if atom:
        link = next((el for el in entry.findall(ATOM + "link")
                     if el.get("rel", "alternate") == "alternate" and el.get("href")), None)
        href = link.get("href") if link is not None else None
        date = first(entry, ATOM + "published", ATOM + "updated")
        title = entry.find(ATOM + "title")
        content = entry.find(ATOM + "content")
        if content is None or "src" in content.attrib:
            summary = entry.find(ATOM + "summary")
            if summary is not None:
                content = summary
    else:
        link = entry.find("link")
        href = text(link)
        if (link is None and native_id and uid.get("isPermaLink", "true") == "true"
                and native_id.strip().startswith("https://")):
            link, href = uid, native_id.strip()
        date = first(entry, "pubDate", DC_DATE)
        title = entry.find("title")
        content = first(entry, ENCODED, "description")
    url = resolve(xml_base(link, origin), href) if link is not None else None
    fields = {"position": position, "idField": field(uid), "dateField": field(date),
              "titleField": field(title), "contentField": field(content)}
    heading = feed_text(title, True, origin)[0] if atom else text(title)
    value, links = feed_text(content, atom, origin, item_url=None if atom else url)
    return record(origin, url, heading, text(date), value, links, fields, native_id)


def feed(data, origin):
    root = parse(data, etree.XMLParser(encoding="utf-8", no_network=True, load_dtd=False,
                                      resolve_entities=False, remove_comments=True, remove_pis=True))
    # Reject the XML declaration of a DTD, not an HTML doctype inside CDATA.
    if root.getroottree().docinfo.doctype:
        raise ValueError
    atom = root.tag == ATOM + "feed"
    if atom:
        entries = root.findall(ATOM + "entry")
    elif root.tag == "rss" and root.find("channel") is not None:
        entries = root.findall("channel/item")
    else:
        raise ValueError
    if len(entries) > 1024:
        raise ValueError
    unique = {}
    link_count = 0
    for position, entry in enumerate(entries, 1):
        item = feed_entry(entry, atom, origin, position)
        link_count += len(item["links"])
        if link_count > 4096:
            raise ValueError
        key = item["id"]
        if key in unique:
            unique[key]["provenance"].setdefault("duplicates", []).append(position)
        else:
            unique[key] = item
    return {"format": "atom" if atom else "rss", "status": "ok", "records": list(unique.values())}


def extract(data, kind, origin):
    if not data or b"\x00" in data:
        raise ValueError
    data.decode("utf-8")
    if kind == "html":
        return {"format": "html", **article(data, origin)}
    if kind == "feed":
        return feed(data, origin)
    raise ValueError
