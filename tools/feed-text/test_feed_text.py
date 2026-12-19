"""Synthetic offline fixtures for the installed command, never live feeds."""

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


BIN = Path(os.environ["FEED_TEXT"])
APP = BIN.parent.parent / "libexec/feed-text"
URL = "https://example.invalid/news/latest"
STAMP = "2025-03-01T10:00:00Z"
RSS = b'''<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"
 xmlns:content="http://purl.org/rss/1.0/modules/content/">
 <channel><item><guid isPermaLink="false">opaque-SENTINEL</guid>
  <title>Wind &amp; rain</title><link>../posts/one?q=SENTINEL#part</link>
  <pubDate>Sat, 22 Feb 2025 15:00:00 +0100</pubDate>
  <description>teaser</description><content:encoded><![CDATA[
    <p>First <b>story</b> with <a href="two">context</a>.</p>
    <script src="https://example.invalid/SENTINEL">SENTINEL</script>]]></content:encoded>
 </item><item><guid>opaque-SENTINEL</guid><title>later copy</title></item>
 <item><title/><description/><pubDate/></item><item/></channel></rss>'''
ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom" xml:base="../journal/">
 <entry xml:base="daily/"><id>urn:one</id><title type="html">&lt;i&gt;Day&lt;/i&gt;</title>
  <link rel="self" href="ignore"/><link href="first"/>
  <published>2025-01-03T13:00:00Z</published><updated>2025-01-04T13:00:00Z</updated>
  <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">
   <p>See <a href="../index">index</a></p><p>More</p></div></content>
 </entry><entry><id>urn:two</id><updated>yesterday</updated>
  <summary>Plain &lt;literal&gt;</summary></entry>
 <entry><id>urn:three</id><content src="https://example.invalid/SENTINEL"/></entry>
 </feed>'''
ATOM_SUMMARY = b'''<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><id>urn:external</id><content src="https://example.invalid/SENTINEL" type="text/html"/>
  <summary>Trains start in April.</summary></entry>
 <entry><id>urn:empty</id><content/><summary>Not the content</summary></entry>
 </feed>'''
PAGE = '''<!doctype html><html><head><title>Próba</title><base href="../posts/">
 <meta property="article:published_time" content="2025-02-01">
 <link rel="stylesheet" href="https://example.invalid/SENTINEL"></head>
 <body><nav>Menu</nav><main>Ad<article><p>Język <b>polski</b> &amp; English.
 <script>fetch('SENTINEL')</script><img src="https://example.invalid/SENTINEL">
 <p>Read <a href="next?auth=SENTINEL#x">more</a>.<aside>Skip</aside>
 <span hidden>SENTINEL</span><iframe src="file:///SENTINEL">frame</iframe>
 <p>Unclosed'''.encode()
SHELL = b'''<title>Weather</title><meta name="description" content="SENTINEL">
 <body><nav>Home</nav><main>Loading...</main><noscript>Enable JavaScript</noscript>
 <script src="https://example.invalid/SENTINEL"></script>'''
HTML_DESCRIPTION = b'''<rss><channel><item><description><![CDATA[<!DOCTYPE html>
 <html><body>Story</body></html>]]></description></item></channel></rss>'''
EXTERNAL_DTD = b'<!DOCTYPE rss SYSTEM "https://example.invalid/SENTINEL"><rss><channel/></rss>'
DTD = b'''<!DOCTYPE rss [<!ENTITY x SYSTEM "https://example.invalid/SENTINEL">]>
 <rss><channel><item><title>&x;</title></item></channel></rss>'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


class FeedTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.work / "private-source"
        self.origin = self.work / "origin"
        self.out = self.work / "result"
        for path in (self.source, self.origin):
            path.touch(mode=0o600)

    def prepare(self, data, kind="feed", **overrides):
        self.source.write_bytes(data)
        metadata = {"url": URL, "format": kind, "retrievedAt": STAMP, "sha256": sha(data), **overrides}
        self.origin.write_text(json.dumps(metadata))

    def invoke(self, code=0):
        job = subprocess.run([BIN, "--origin", self.origin, "--out", self.out, self.source],
                             capture_output=True, timeout=10)
        self.assertEqual(job.stdout, b"")
        self.assertNotIn(b"SENTINEL", job.stderr)
        self.assertNotIn(b"private-source", job.stderr)
        self.assertEqual(job.returncode, code, job.stderr)
        if code == 0:
            self.assertEqual(job.stderr, b"")
        if code == 3:
            self.assertIn(b"Firecrawl", job.stderr)

    def extract(self, data, kind="feed", code=0, **overrides):
        self.prepare(data, kind, **overrides)
        self.invoke(code)
        if code == 1:
            self.assertFalse(self.out.exists())
            return
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)
        raw = self.out.read_bytes()
        self.assertNotIn(b"SENTINEL", raw)
        self.out.unlink()
        result = json.loads(raw)
        self.assertEqual(result["sourceSha256"], sha(data))
        self.assertEqual(result["sourceBytes"], len(data))
        self.assertEqual(result["sourceUrl"], overrides.get("url", URL))
        self.assertEqual(result["originSha256"], sha(self.origin.read_bytes()))
        self.assertEqual(result["retrievedAt"], overrides.get("retrievedAt", STAMP))
        self.assertEqual(result["status"], "ok" if not code else "needs-render")
        return result

    def test_check(self):
        job = subprocess.run([BIN, "--check"], capture_output=True, check=True, timeout=10)
        self.assertIn(b"RSS, Atom, static HTML, render request", job.stdout)

    def test_rss_duplicates_dates_and_presence(self):
        result = self.extract(RSS)
        self.assertEqual(result, self.extract(RSS))
        self.assertEqual(result["format"], "rss")
        first, empty, missing = result["records"]
        self.assertEqual(first["sourceUrl"], "https://example.invalid/posts/one")
        self.assertEqual(first["title"], "Wind & rain")
        self.assertEqual(first["sourceDate"], "Sat, 22 Feb 2025 15:00:00 +0100")
        self.assertEqual(first["content"], "First story with context.")
        self.assertEqual(first["links"], ["https://example.invalid/posts/two"])
        self.assertEqual(first["provenance"], {"position": 1, "duplicates": [2], "idField": "guid",
                         "titleField": "title", "dateField": "pubDate", "contentField": "encoded"})
        for key in ("title", "sourceDate", "content"):
            self.assertEqual(empty[key], "")
            self.assertIsNone(missing[key])
        self.assertIsNone(missing["sourceUrl"])
        changed = self.extract(RSS.replace(b"Wind", b"Sun"), retrievedAt="2025-03-02T10:00:00Z")
        self.assertEqual(first["id"], changed["records"][0]["id"])
        self.assertNotEqual(first["id"], self.extract(RSS, url=URL + "2")["records"][0]["id"])

    def test_link_fallback_and_private_projection(self):
        data = b'''<rss><channel><item><link>/a</link></item><item><link>../a</link></item>
          <item><link>/a?item=1</link></item><item><link>/a?item=2</link></item>
          <item><link>https://SENTINEL@example.invalid/no</link></item></channel></rss>'''
        first, a, b, invalid = self.extract(data)["records"]
        self.assertEqual(first["provenance"]["duplicates"], [2])
        self.assertEqual(a["sourceUrl"], b["sourceUrl"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertIsNone(invalid["sourceUrl"])

    def test_filtered_item_urls_still_distinguish_entries_and_resolve_links(self):
        item = b'''<item><title>Update</title><link>https://publisher.invalid/articles/caf%C3%A9</link>
          <description><![CDATA[<a href="two">Next</a>]]></description></item>'''
        other = item.replace(b"</link>", b"-2</link>")
        result = self.extract(b"<rss><channel>" + item + other + item + b"</channel></rss>")
        self.assertNotIn("caf%C3%A9", json.dumps(result))
        first, second = result["records"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["provenance"]["duplicates"], [3])
        for record in (first, second):
            self.assertIsNone(record["sourceUrl"])
            self.assertEqual(record["provenance"]["idField"], "url")
            self.assertEqual(record["links"], ["https://publisher.invalid/articles/two"])

    def test_long_item_urls_keep_identity_and_link_base(self):
        query = b"?utm_source=SENTINEL" + b"x" * 2020
        item = (b"<item><title>Update</title><link>https://publisher.invalid/posts/one" + query +
                b'</link><description><![CDATA[<a href="next">Next</a>]]></description></item>')
        other = item.replace(b"/one", b"/two")
        result = self.extract(b"<rss><channel>" + item + other + item + b"</channel></rss>")
        first, second = result["records"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["provenance"]["duplicates"], [3])
        for record, path in ((first, "one"), (second, "two")):
            self.assertEqual(record["sourceUrl"], "https://publisher.invalid/posts/" + path)
            self.assertEqual(record["links"], ["https://publisher.invalid/posts/next"])

    def test_opaque_guid_preserves_internal_spaces(self):
        item = b'<item><guid isPermaLink="false">a  b</guid></item>'
        data = b"<rss><channel>" + item + item.replace(b"a  b", b"a b") + item + b"</channel></rss>"
        first, second = self.extract(data)["records"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["provenance"]["duplicates"], [3])
        self.assertEqual(second["provenance"]["position"], 2)

    def test_guid_permalink_and_non_permalink(self):
        data = b'''<rss><channel><item><guid>https://example.invalid/a</guid></item>
          <item><guid isPermaLink="false">https://example.invalid/b</guid></item></channel></rss>'''
        link, opaque = self.extract(data)["records"]
        self.assertEqual(link["sourceUrl"], "https://example.invalid/a")
        self.assertIsNone(opaque["sourceUrl"])

    def test_atom_bases_dates_and_out_of_line_content(self):
        result = self.extract(ATOM)
        self.assertEqual(result["format"], "atom")
        first, plain, external = result["records"]
        self.assertEqual(first["title"], "Day")
        self.assertEqual(first["sourceUrl"], "https://example.invalid/journal/daily/first")
        self.assertEqual(first["sourceDate"], "2025-01-03T13:00:00Z")
        self.assertEqual(first["content"], "See index\nMore")
        self.assertEqual(first["links"], ["https://example.invalid/journal/index"])
        self.assertEqual(plain["provenance"]["dateField"], "updated")
        self.assertEqual(plain["sourceDate"], "yesterday")
        self.assertEqual(plain["content"], "Plain <literal>")
        self.assertIsNone(external["content"])
        self.assertEqual(external["provenance"]["contentField"], "content")

    def test_atom_summary_replaces_external_but_not_empty_content(self):
        external, empty = self.extract(ATOM_SUMMARY)["records"]
        self.assertEqual(external["content"], "Trains start in April.")
        self.assertEqual(external["provenance"]["contentField"], "summary")
        self.assertEqual(empty["content"], "")
        self.assertEqual(empty["provenance"]["contentField"], "content")

    def test_atom_network_path_base_precedes_relative_bases(self):
        data = b'''<feed xmlns="http://www.w3.org/2005/Atom" xml:base="//publisher.invalid/daily/">
          <entry xml:base="more/"><link href="next"/>
            <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">
              <a href="post">post</a></div></content></entry>
          <entry xml:base="more/"><content type="html" xml:base="../">
            &lt;a href="other"&gt;other&lt;/a&gt;</content></entry></feed>'''
        xhtml, escaped = self.extract(data)["records"]
        self.assertEqual(xhtml["sourceUrl"], "https://publisher.invalid/daily/more/next")
        self.assertEqual(xhtml["links"], ["https://publisher.invalid/daily/more/post"])
        self.assertEqual(escaped["links"], ["https://publisher.invalid/daily/other"])

    def test_atom_xhtml_anchors_inherit_nested_xml_bases(self):
        data = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <content type="xhtml" xml:base="daily/"><div xmlns="http://www.w3.org/1999/xhtml">
            <div xml:base="../../articles/"><a href="post">post</a>
              <a xml:base="more/" href="post">more</a></div>
            <a href="post">daily</a>
          </div></content></entry></feed>'''
        item, = self.extract(data)["records"]
        self.assertEqual(item["links"], ["https://example.invalid/articles/post",
                                        "https://example.invalid/articles/more/post",
                                        "https://example.invalid/news/daily/post"])

    def test_recover_html_without_boilerplate(self):
        item, = self.extract(PAGE, "html")["records"]
        self.assertEqual(item["title"], "Próba")
        self.assertEqual(item["content"], "Język polski & English.\nRead more.\nUnclosed")
        self.assertEqual(item["links"], ["https://example.invalid/posts/next"])
        self.assertEqual(item["sourceDate"], "2025-02-01")
        self.assertEqual(item["provenance"]["contentField"], "article")
        other, = self.extract(b"<main><p>Changed", "html")["records"]
        self.assertEqual(item["id"], other["id"])
        self.assertIsNone(other["title"])
        self.assertIsNone(other["sourceDate"])

    def test_empty_html_base_keeps_page_url(self):
        for href in (b"", b"  "):
            page = b'<base href="' + href + b'"><article><a href="next">Next</a></article>'
            item, = self.extract(page, "html")["records"]
            self.assertEqual(item["links"], ["https://example.invalid/news/next"])

    def test_article_date_and_visible_body(self):
        data = b'''<body><header><time datetime="unrelated"></time></header>
          <article hidden>SENTINEL</article><article><h1>Title</h1>
          <time datetime="2025-03-01"></time><p>Story</p></article>'''
        item, = self.extract(data, "html")["records"]
        self.assertEqual(item["sourceDate"], "2025-03-01")
        self.assertEqual(item["content"], "Title\nStory")

    def test_story_header_supplies_heading_and_date_not_site_or_event(self):
        page = b'''<header><h1>News desk</h1><time datetime="unrelated"></time></header>
          <main><header><h1>New line opens</h1><time datetime="2026-03-01">March 1</time></header>
          <p>Trains start on <time datetime="2026-04-04">April 4</time>.</p></main>'''
        for tag in (b"main", b"article"):
            item, = self.extract(page.replace(b"main", tag), "html")["records"]
            self.assertEqual(item["title"], "New line opens")
            self.assertEqual(item["sourceDate"], "2026-03-01")
            self.assertEqual(item["content"], "New line opens\nMarch 1\nTrains start on April 4.")
            self.assertEqual(item["provenance"]["titleField"], "h1")
            self.assertEqual(item["provenance"]["dateField"], "time")

    def test_escalate_without_claim_or_request(self):
        for page in (SHELL, SHELL.replace(b"Loading...", b"<h1>Today</h1>Loading article..."),
                     b'<main><h2>News today</h2>Loading...</main><script src="app.js"></script>',
                     SHELL.replace(b"Loading...", b"<h3>News</h3><h6><b>Local</b></h6>Please wait")):
            result = self.extract(page, "html", 3)
            self.assertEqual(result["escalation"], "firecrawl")
            self.assertEqual(result["records"], [])

    def test_header_and_date_do_not_turn_a_script_shell_into_an_article(self):
        page = (b'<article><header><h1>Story</h1><time datetime="2026-03-01">March 1</time></header>'
                b'<p>Loading...</p></article><script src="app.js"></script>')
        for shell in (page, page.replace(b"<header>", b"").replace(b"</header>", b""),
                      page.replace(b"<header>", b"<header>By Editor"), page.replace(b"article", b"main")):
            result = self.extract(shell, "html", 3)
            self.assertEqual(result["escalation"], "firecrawl")
            self.assertEqual(result["records"], [])

        item, = self.extract(page.replace(b"<p>Loading...</p>", b"Body text"), "html")["records"]
        self.assertEqual(item["title"], "Story")
        self.assertEqual(item["sourceDate"], "2026-03-01")
        self.assertEqual(item["content"], "Story\nMarch 1\nBody text")

    def test_scripted_article_keeps_headings_and_body_even_when_text_matches(self):
        page = b"<main><h1>Today</h1>Today</main><script>run()</script>"
        item, = self.extract(page, "html")["records"]
        self.assertEqual(item["content"], "Today\nToday")

    def test_html_doctype_in_cdata_is_not_an_xml_dtd(self):
        item, = self.extract(HTML_DESCRIPTION)["records"]
        self.assertEqual(item["content"], "Story")

    def test_malformed_xml_dtd_wrong_root_and_limits(self):
        for data in (RSS[:-10], DTD, EXTERNAL_DTD, b"<html/>", b"\xff", b"",
                     b"<rss><channel>" + b"<item/>" * 1025 + b"</channel></rss>",
                     b"x" * (2 * 1024**2 + 1)):
            self.extract(data, code=1)

    def test_origin_and_private_files(self):
        for changes in ({"url": URL + "?SENTINEL"}, {"url": "file:///SENTINEL"},
                        {"retrievedAt": "2025-02-29T10:00:00Z"}, {"sha256": "0" * 64}):
            self.extract(RSS, code=1, **changes)
        self.prepare(RSS)
        self.out.write_bytes(b"keep")
        self.invoke(1)
        self.assertEqual(self.out.read_bytes(), b"keep")
        self.out.unlink()
        self.source.chmod(0o644)
        self.invoke(1)
        self.source.chmod(0o600)
        alias = self.work / "alias"
        os.link(self.source, alias)
        self.invoke(1)
        self.source.unlink()
        self.source.symlink_to(alias)
        self.invoke(1)
        self.assertFalse(self.out.exists())

    def test_no_external_resolution_socket_or_helper(self):
        guard = '''
import os, sys
sys.path.insert(0, sys.argv[1])
import extract
def trap(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.posix_spawn", "os.system")):
        os._exit(99)
sys.addaudithook(trap)
extract.NoResources.resolve = lambda *args: os._exit(98)
try:
    extract.extract(sys.stdin.buffer.read(), sys.argv[2], sys.argv[3])
except ValueError:
    sys.exit(1)
'''
        for data, kind, expected in ((RSS, "feed", 0), (ATOM, "feed", 0), (ATOM_SUMMARY, "feed", 0),
                                     (PAGE, "html", 0), (SHELL, "html", 0), (HTML_DESCRIPTION, "feed", 0),
                                     (DTD, "feed", 1), (EXTERNAL_DTD, "feed", 1)):
            job = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", guard, APP, kind, URL],
                                 input=data, capture_output=True, timeout=10)
            self.assertEqual(job.returncode, expected, job.stderr)
