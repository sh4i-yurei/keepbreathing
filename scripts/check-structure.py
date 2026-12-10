#!/usr/bin/env python3
"""Structural checks the HTML validator does not perform.

The Nu validator checks the markup against the HTML spec. It does not know
whether an image path points at a file that exists, which is the easiest
mistake to make when hand-coding a blog post into blog.html and the hardest
to see by skimming. Nor does it know whether a same-site link such as
blog.html#vaultwarden names an id that exists, or whether the home page's
hand-written recent-posts list still matches the newest posts in blog.html.

Checks site/ by default, or the folder given as the only argument. Exits
non-zero if anything fails, so it works as a CI gate.
"""

import os
import re
import sys
from html.parser import HTMLParser

SITE = "site"
VOID = {
    "img",
    "br",
    "hr",
    "meta",
    "link",
    "input",
    "source",
    "area",
    "base",
    "col",
    "embed",
    "param",
    "track",
    "wbr",
}

# How many posts the home page's recent-posts panel lists.
RECENT = 5

# A same-site link with a fragment: a page with no directory, optionally
# root-relative, then #id. Anything else is not the link check's business.
FRAGMENT_LINK = re.compile(r"^/?[A-Za-z0-9._-]+\.html#.+$")


class Element:
    """One element of a parsed page: its tag, attributes and children.

    Children are Elements and strings of text, in document order.
    """

    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = attrs
        self.children = []

    def has_class(self, name):
        value = self.attrs.get("class")
        return value is not None and name in value.split()

    def find_all(self, tag, name):
        """Every descendant with this tag and class, in document order."""
        found = []
        for child in self.children:
            if isinstance(child, Element):
                if child.tag == tag and child.has_class(name):
                    found.append(child)
                found += child.find_all(tag, name)
        return found

    def find(self, tag, name):
        """The first descendant with this tag and class, or None."""
        found = self.find_all(tag, name)
        return found[0] if found else None

    def text(self):
        return "".join(
            child.text() if isinstance(child, Element) else child
            for child in self.children
        )


class Page(HTMLParser):
    """Parses one page into an element tree.

    Along the way it records tag-balance errors, the elements left open, the
    id attributes of its elements and the href of each link.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Element(None, {})
        self.stack = []
        self.errors = []
        self.ids = []
        self.links = []

    def current(self):
        return self.stack[-1][0] if self.stack else self.root

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        element = Element(tag, attrs)
        self.current().children.append(element)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag not in VOID:
            self.stack.append((element, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack:
            self.errors.append("line %d: stray </%s>" % (self.getpos()[0], tag))
        elif self.stack[-1][0].tag != tag:
            self.errors.append(
                "line %d: </%s> closes <%s> opened at line %d"
                % (self.getpos()[0], tag, self.stack[-1][0].tag, self.stack[-1][1])
            )
        else:
            self.stack.pop()

    def handle_data(self, data):
        self.current().children.append(data)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse(source):
    page = Page()
    page.feed(source)
    return page


def check(source, page, folder, pages):
    """Return a list of problems found in one page.

    source is the page's text and page its parse; folder is the site folder
    and pages every page in it, by name.
    """
    problems = list(page.errors)
    problems += [
        "unclosed <%s> opened at line %d" % (element.tag, line)
        for element, line in page.stack
    ]

    for src_attr in re.findall(r'<img[^>]+src="([^"]+)"', source):
        if src_attr.startswith(("http://", "https://", "data:", "//")):
            continue
        target = os.path.join(folder, src_attr.lstrip("/"))
        if not os.path.exists(target):
            problems.append("image not found: %s" % src_attr)

    for tag in re.findall(r"<img[^>]*>", source):
        missing = [a for a in ("alt=", "width=", "height=") if a not in tag]
        if missing:
            problems.append("img missing %s: %s" % (", ".join(missing), tag[:70]))

    for dupe in sorted({i for i in page.ids if page.ids.count(i) > 1}):
        problems.append("duplicate id: %s" % dupe)

    for href in page.links:
        if not FRAGMENT_LINK.match(href):
            continue
        target, _, fragment = href.partition("#")
        target = target.lstrip("/")
        if target not in pages:
            problems.append("broken link: %s (no page %s)" % (href, target))
        elif fragment not in pages[target].ids:
            problems.append(
                'broken link: %s (no id="%s" in %s)' % (href, fragment, target)
            )

    return problems


def text_of(parent, tag, name):
    """The text of parent's first tag.name, or "" when either is missing."""
    element = parent.find(tag, name) if parent else None
    return element.text() if element else ""


def tags_of(parent):
    """The tag spans inside parent's span.post-tags, trimmed, joined by a space."""
    tags = parent.find("span", "post-tags") if parent else None
    if tags is None:
        return ""
    return " ".join(
        child.text().strip()
        for child in tags.children
        if isinstance(child, Element) and child.tag == "span"
    )


def collapse(text):
    return " ".join(text.split())


def blog_posts(blog):
    """The blog's posts in document order, as the panel should show them."""
    posts = []
    for article in blog.root.find_all("article", "post-item"):
        row = article.find("button", "post-row")
        posts.append(
            {
                "date": text_of(row, "span", "post-date"),
                "title": collapse(text_of(row, "span", "post-title")),
                "link": "blog.html#" + (article.attrs.get("id") or ""),
                "tags": tags_of(row),
            }
        )
    return posts


def panel_entries(panel):
    """The recent-posts panel's entries, in the order it lists them."""
    entries = []
    for entry in panel.find_all("div", "post-entry"):
        title = entry.find("a", "post-title")
        entries.append(
            {
                "date": text_of(entry, "span", "post-date"),
                "title": collapse(title.text()) if title else "",
                "link": (title.attrs.get("href") if title else None) or "",
                "tags": tags_of(entry),
            }
        )
    return entries


def recent_posts(pages):
    """Problems with index.html's recent-posts panel, measured against blog.html.

    The panel must list the newest posts, newest first, with the same date,
    title, link and tags as the blog. Posts with the same date keep the
    blog's order.
    """
    problems = []
    blog = pages.get("blog.html")
    panel = pages["index.html"].root.find("div", "recent-posts")
    if blog is None:
        problems.append("recent posts: blog.html not found")
    if panel is None:
        problems.append("recent posts: index.html has no recent posts list")
    if problems:
        return problems

    # Dates are written YYYY-MM-DD, so their text sorts as the dates do, and
    # sorted() is stable, so a tie keeps the order of the blog.
    expected = sorted(blog_posts(blog), key=lambda post: post["date"], reverse=True)[
        :RECENT
    ]
    found = panel_entries(panel)
    if len(found) != len(expected):
        problems.append(
            "recent posts: expected %d entries, found %d" % (len(expected), len(found))
        )
    for n, (entry, post) in enumerate(zip(found, expected), 1):
        for field in ("date", "title", "link", "tags"):
            if entry[field] != post[field]:
                problems.append(
                    'recent post %d: %s is "%s", expected "%s" (%s)'
                    % (n, field, entry[field], post[field], post["link"])
                )
    return problems


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    folder = argv[0] if argv else SITE

    names = sorted(p for p in os.listdir(folder) if p.endswith(".html"))
    if not names:
        print("no pages found in %s/" % folder)
        return 1

    sources = {name: read(os.path.join(folder, name)) for name in names}
    pages = {name: parse(source) for name, source in sources.items()}

    failed = False
    for name in names:
        problems = check(sources[name], pages[name], folder, pages)
        if name == "index.html":
            problems += recent_posts(pages)
        if problems:
            failed = True
            print("FAIL %s" % name)
            for p in problems:
                print("     %s" % p)
        else:
            print("ok   %s" % name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
