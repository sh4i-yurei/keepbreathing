"""Tests for scripts/check-structure.py.

Each test builds a small site folder in tmp_path, runs the checker on it the
way CI does, and checks the exit code and the exact lines it prints. New
checks get new cases here the same way.
"""

import importlib.util
import locale
import runpy
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check-structure.py"

# mutmut names this file's mutants after this exact module name; a test that
# loads the script under any other name can't be matched to its mutants.
_spec = importlib.util.spec_from_file_location("scripts.check-structure", SCRIPT)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

INDENT = "     "


# ----------------------------------------------------------------- fixtures --


def post(pid, date, title, tags):
    return {"id": pid, "date": date, "title": title, "tags": tags}


def six_posts():
    """The blog fixture: six posts, newest first, two tags each."""
    return [
        post("p1", "2026-09-13", "Post one", ["#homelab", "#linux"]),
        post("p2", "2026-09-11", "Post two", ["#dev", "#linux"]),
        post("p3", "2026-09-07", "Post three", ["#dev", "#networking"]),
        post("p4", "2026-08-20", "Post four", ["#dev", "#security"]),
        post("p5", "2026-08-06", "Post five", ["#homelab", "#security"]),
        post("p6", "2026-08-04", "Post six", ["#networking", "#security"]),
    ]


def entry_for(p):
    """The index entry that correctly lists post p."""
    return {
        "date": p["date"],
        "title": p["title"],
        "href": "blog.html#" + (p["id"] or ""),
        "tags": p["tags"],
    }


def tags_html(tags):
    return (
        '<span class="post-tags">'
        + " ".join('<span class="tag-x">%s</span>' % t for t in tags)
        + "</span>"
    )


def page(body):
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head><title>t</title></head>\n'
        "<body>\n%s\n</body>\n</html>\n" % body
    )


def blog_html(posts, extra=""):
    """A blog page. A key missing from a post leaves that piece out."""
    items = []
    for p in posts:
        id_attr = ' id="%s"' % p["id"] if p.get("id") else ""
        row = ""
        if "date" in p:
            row += '<span class="post-date">%s</span>' % p["date"]
        if "title" in p:
            row += '<span class="post-title">%s</span>' % p["title"]
        if "tags" in p:
            row += tags_html(p["tags"])
        items.append(
            '<article class="post-item"%s>\n'
            '<button class="post-row" type="button">%s</button>\n'
            '<div class="post-body"><p>Body.</p></div>\n'
            "</article>" % (id_attr, row)
        )
    return page(extra + "\n".join(items))


def index_html(entries, extra=""):
    """An index page with a recent-posts panel. A missing key leaves that piece out."""
    rows = []
    for e in entries:
        row = ""
        if "date" in e:
            row += '<span class="post-date">%s</span>' % e["date"]
        if "title" in e:
            row += '<a href="%s" class="post-title">%s</a>' % (e["href"], e["title"])
        if "tags" in e:
            row += tags_html(e["tags"])
        rows.append('<div class="post-entry">%s</div>' % row)
    panel = (
        '<div class="recent-posts">\n'
        '<div class="recent-posts-header">$ tail -n 5 stdout.log</div>\n'
        '%s\n<a href="blog.html" class="all-posts">→ all posts</a>\n'
        "</div>" % "\n".join(rows)
    )
    return page(extra + panel)


def make_site(root, posts=None, entries=None, pages=None):
    """Write a site folder. posts and entries default to the blog fixture."""
    root.mkdir(parents=True, exist_ok=True)
    if posts is None:
        posts = six_posts()
    if entries is None:
        entries = [entry_for(p) for p in posts[:5]]
    (root / "blog.html").write_text(blog_html(posts), encoding="utf-8")
    (root / "index.html").write_text(index_html(entries), encoding="utf-8")
    for name, html in (pages or {}).items():
        (root / name).write_text(html, encoding="utf-8")
    return root


def run(folder, capsys):
    code = checker.main([str(folder)])
    return code, capsys.readouterr().out.splitlines()


def problem(text):
    return INDENT + text


def recent_lines(lines):
    return [line for line in lines if line.startswith(INDENT + "recent post")]


def link_lines(lines):
    return [line for line in lines if line.startswith(INDENT + "broken link:")]


# -------------------------------------------------------------------- cases --


def test_case_01_real_site_passes(monkeypatch, capsys):
    monkeypatch.chdir(REPO)
    code = checker.main([])
    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert "ok   index.html" in lines
    assert "ok   blog.html" in lines


def test_fixture_site_passes(tmp_path, capsys):
    code, lines = run(make_site(tmp_path / "s"), capsys)
    assert code == 0
    assert lines == ["ok   blog.html", "ok   index.html"]


def test_case_03_retitled_post(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[0]["title"] = "Post one renamed"
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert "FAIL index.html" in lines
    assert recent_lines(lines) == [
        problem(
            'recent post 1: title is "Post one", expected "Post one renamed" (blog.html#p1)'
        )
    ]


def test_case_04_wrong_date(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[2]["date"] = "2026-09-08"
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert "FAIL index.html" in lines
    assert recent_lines(lines) == [
        problem(
            'recent post 3: date is "2026-09-08", expected "2026-09-07" (blog.html#p3)'
        )
    ]


def test_case_05_link_without_fragment(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[1]["href"] = "blog.html"
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem(
            'recent post 2: link is "blog.html", expected "blog.html#p2" (blog.html#p2)'
        )
    ]


def test_case_06_changed_tags(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[3]["tags"] = ["#dev", "#security"]
    entries[3]["tags"] = ["#dev", "#linux"]
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem(
            'recent post 4: tags is "#dev #linux", expected "#dev #security" (blog.html#p4)'
        )
    ]


def test_case_07_order_enforced_every_problem_reported(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[0], entries[1] = entries[1], entries[0]
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    for wanted in [
        'recent post 1: date is "2026-09-11", expected "2026-09-13" (blog.html#p1)',
        'recent post 1: title is "Post two", expected "Post one" (blog.html#p1)',
        'recent post 1: link is "blog.html#p2", expected "blog.html#p1" (blog.html#p1)',
        'recent post 2: date is "2026-09-13", expected "2026-09-11" (blog.html#p2)',
        'recent post 2: title is "Post one", expected "Post two" (blog.html#p2)',
        'recent post 2: link is "blog.html#p1", expected "blog.html#p2" (blog.html#p2)',
    ]:
        assert problem(wanted) in lines


def test_case_08_new_post_must_reach_index(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts.append(post("p7", "2026-10-01", "Post seven", ["#dev", "#life"]))
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert (
        problem(
            'recent post 1: link is "blog.html#p1", expected "blog.html#p7" '
            "(blog.html#p7)"
        )
        in lines
    )


def test_case_09_count_enforced(tmp_path, capsys):
    posts = six_posts()
    code, lines = run(
        make_site(tmp_path / "a", posts, [entry_for(p) for p in posts[:4]]), capsys
    )
    assert code == 1
    assert recent_lines(lines) == [problem("recent posts: expected 5 entries, found 4")]

    code, lines = run(make_site(tmp_path / "b", posts, []), capsys)
    assert code == 1
    assert recent_lines(lines) == [problem("recent posts: expected 5 entries, found 0")]


def test_case_10_short_blog_needs_short_list(tmp_path, capsys):
    posts = six_posts()[:3]
    code, lines = run(
        make_site(tmp_path / "a", posts, [entry_for(p) for p in posts]), capsys
    )
    assert code == 0
    assert recent_lines(lines) == []

    five = [entry_for(p) for p in six_posts()[:5]]
    code, lines = run(make_site(tmp_path / "b", posts, five), capsys)
    assert code == 1
    assert recent_lines(lines) == [problem("recent posts: expected 3 entries, found 5")]


def test_case_11_ties_keep_document_order(tmp_path, capsys):
    posts = six_posts()
    posts[2]["date"] = "2026-09-11"
    in_order = [entry_for(p) for p in posts[:5]]
    code, lines = run(make_site(tmp_path / "a", posts, in_order), capsys)
    assert code == 0
    assert recent_lines(lines) == []

    swapped = list(in_order)
    swapped[1], swapped[2] = swapped[2], swapped[1]
    code, lines = run(make_site(tmp_path / "b", posts, swapped), capsys)
    assert code == 1
    assert (
        problem(
            'recent post 2: title is "Post three", expected "Post two" (blog.html#p2)'
        )
        in lines
    )


def test_case_12_broken_fragment_link_both_forms(tmp_path, capsys):
    about = page('<a href="blog.html#nope">a</a> <a href="/blog.html#gone">b</a>')
    code, lines = run(make_site(tmp_path / "s", pages={"about.html": about}), capsys)
    assert code == 1
    assert lines[:3] == [
        "FAIL about.html",
        problem('broken link: blog.html#nope (no id="nope" in blog.html)'),
        problem('broken link: /blog.html#gone (no id="gone" in blog.html)'),
    ]


def test_case_13_link_to_missing_page(tmp_path, capsys):
    about = page('<a href="nothere.html#x">a</a>')
    code, lines = run(make_site(tmp_path / "s", pages={"about.html": about}), capsys)
    assert code == 1
    assert lines[:2] == [
        "FAIL about.html",
        problem("broken link: nothere.html#x (no page nothere.html)"),
    ]


def test_case_14_links_outside_scope_left_alone(tmp_path, capsys):
    about = page(
        '<a href="https://example.com/a.html#x">a</a>\n'
        '<a href="//example.com/a.html#x">b</a>\n'
        '<a href="#top">c</a>\n'
        '<a href="blog.html#p1">d</a>\n'
        '<a href="./blog.html#x">e</a>\n'
        '<a href="blog.html?q#x">f</a>\n'
        '<a href="posts/blog.html#x">g</a>\n'
        '<a href="blog.html#">h</a>\n'
        "<a>i</a>"
    )
    code, lines = run(make_site(tmp_path / "s", pages={"about.html": about}), capsys)
    assert code == 0
    assert "ok   about.html" in lines
    assert link_lines(lines) == []


def test_case_15_folder_argument_governs_every_check(tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    site = tmp_path / "fixture"
    (site / "images").mkdir(parents=True)
    (site / "images" / "a.png").write_bytes(b"png")
    (site / "a.html").write_text(
        page('<img src="images/a.png" alt="a" width="1" height="1">'), encoding="utf-8"
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   a.html"]


def test_case_15_root_relative_image_resolves_in_folder(tmp_path, capsys):
    site = tmp_path / "fixture"
    (site / "images").mkdir(parents=True)
    (site / "images" / "a.png").write_bytes(b"png")
    (site / "a.html").write_text(
        page('<img src="/images/a.png" alt="a" width="1" height="1">'), encoding="utf-8"
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   a.html"]


def test_case_16_existing_checks_still_hold(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    (site / "a.html").write_text(
        "<html><body>\n"
        "<section>\n"
        '<p id="dup">one</p><p id="dup">two</p>\n'
        '<img src="images/missing.png" alt="m" width="1" height="1">\n'
        '<img src="https://example.com/x.png" width="1" height="1">\n'
        '<img src="data:image/png;base64,AA" alt="d" width="1" height="1">\n'
        '<img src="//example.com/y.png" alt="y" width="1" height="1">\n'
        '<img src="http://example.com/z.png" alt="z">\n'
        "<br>\n"
        "</body></html>\n"
        "</div>\n"
        "</p>\n",
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == [
        "FAIL a.html",
        problem("line 10: </body> closes <section> opened at line 2"),
        problem("line 10: </html> closes <section> opened at line 2"),
        problem("line 11: </div> closes <section> opened at line 2"),
        problem("line 12: </p> closes <section> opened at line 2"),
        problem("unclosed <html> opened at line 1"),
        problem("unclosed <body> opened at line 1"),
        problem("unclosed <section> opened at line 2"),
        problem("image not found: images/missing.png"),
        problem(
            'img missing alt=: <img src="https://example.com/x.png" width="1" height="1">'
        ),
        problem(
            'img missing width=, height=: <img src="http://example.com/z.png" alt="z">'
        ),
        problem("duplicate id: dup"),
    ]


def test_case_16_stray_end_tag(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    (site / "a.html").write_text("<p>x</p>\n</div>\n<br/>\n", encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == ["FAIL a.html", problem("line 2: stray </div>")]


def test_case_16_long_img_tag_is_cut_at_70(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    tag = '<img src="data:image/png;base64,%s" width="1" height="1">' % ("A" * 80)
    (site / "a.html").write_text(tag + "\n", encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == ["FAIL a.html", problem("img missing alt=: " + tag[:70])]


def test_case_16_empty_folder(tmp_path, capsys):
    site = tmp_path / "empty"
    site.mkdir()
    (site / "notes.txt").write_text("x", encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == ["no pages found in %s/" % site]


def test_case_17_missing_panel(tmp_path, capsys):
    site = make_site(tmp_path / "s")
    (site / "index.html").write_text(page("<p>No panel.</p>"), encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == [
        "ok   blog.html",
        "FAIL index.html",
        problem("recent posts: index.html has no recent posts list"),
    ]


def test_case_17_missing_blog(tmp_path, capsys):
    site = make_site(tmp_path / "s")
    (site / "blog.html").unlink()
    code, lines = run(site, capsys)
    assert code == 1
    assert "FAIL index.html" in lines
    assert problem("recent posts: blog.html not found") in lines


def test_case_17_no_index_no_recent_posts_check(tmp_path, capsys):
    site = make_site(tmp_path / "s")
    (site / "index.html").unlink()
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   blog.html"]


def test_case_19_run_as_program_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])

    failing = tmp_path / "failing"
    posts = six_posts()
    make_site(failing / "site", posts, [entry_for(p) for p in posts[:4]])
    monkeypatch.chdir(failing)
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exc.value.code == 1

    passing = tmp_path / "passing"
    make_site(passing / "site")
    monkeypatch.chdir(passing)
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exc.value.code == 0


def test_folder_given_on_the_command_line(tmp_path, monkeypatch, capsys):
    site = make_site(tmp_path / "elsewhere")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(site)])
    code = checker.main()
    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["ok   blog.html", "ok   index.html"]


def test_case_20_title_whitespace_collapsed(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[0]["title"] = "\n        Post\n          one   \n      "
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_case_20_index_title_whitespace_collapsed(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[0]["title"] = "  Post \n  one "
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_tags_are_trimmed_and_joined_by_one_space(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[0]["tags"] = [" #homelab ", "\n#linux\n"]
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_case_21_idless_post_in_newest_five(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[1]["id"] = None
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem(
            'recent post 2: link is "blog.html#p2", expected "blog.html#" (blog.html#)'
        )
    ]


def test_case_22_missing_pieces_read_as_empty(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    del entries[2]["tags"]
    code, lines = run(make_site(tmp_path / "a", posts, entries), capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem('recent post 3: tags is "", expected "#dev #networking" (blog.html#p3)')
    ]

    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts.insert(0, {"id": "p7", "title": "Undated", "tags": ["#dev"]})
    code, lines = run(make_site(tmp_path / "b", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_case_22_entry_without_date_or_title(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[0] = {"tags": posts[0]["tags"]}
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem('recent post 1: date is "", expected "2026-09-13" (blog.html#p1)'),
        problem('recent post 1: title is "", expected "Post one" (blog.html#p1)'),
        problem('recent post 1: link is "", expected "blog.html#p1" (blog.html#p1)'),
    ]


def test_case_22_post_without_its_row(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    site = make_site(tmp_path / "s", posts, entries)
    blog = (site / "blog.html").read_text(encoding="utf-8")
    blog = blog.replace(
        "<body>\n",
        '<body>\n<article class="post-item" id="p0"><p>No row.</p></article>\n',
        1,
    )
    (site / "blog.html").write_text(blog, encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_title_link_without_href_reads_as_empty(tmp_path, capsys):
    posts = six_posts()
    site = make_site(tmp_path / "s", posts)
    index = (site / "index.html").read_text(encoding="utf-8")
    index = index.replace(
        '<a href="blog.html#p1" class="post-title">', '<a class="post-title">', 1
    )
    (site / "index.html").write_text(index, encoding="utf-8")
    code, lines = run(site, capsys)
    assert code == 1
    assert recent_lines(lines) == [
        problem('recent post 1: link is "", expected "blog.html#p1" (blog.html#p1)')
    ]


def test_character_references_compare_as_their_characters(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[0]["title"] = "Tea &amp; toast"
    entries[0]["title"] = "Tea & toast"
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_case_23_only_parsed_ids_count(tmp_path, capsys):
    site = make_site(tmp_path / "a")
    blog = (site / "blog.html").read_text(encoding="utf-8")
    blog = blog.replace(
        "<body>\n",
        '<body>\n<!-- id="ghost" -->\n<div data-x=\'id="ghost2"\'>x</div>\n',
        1,
    )
    (site / "blog.html").write_text(blog, encoding="utf-8")
    (site / "about.html").write_text(
        page('<a href="blog.html#ghost">a</a> <a href="blog.html#ghost2">b</a>'),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 1
    assert link_lines(lines) == [
        problem('broken link: blog.html#ghost (no id="ghost" in blog.html)'),
        problem('broken link: blog.html#ghost2 (no id="ghost2" in blog.html)'),
    ]

    posts = six_posts()
    site = tmp_path / "b"
    site.mkdir()
    (site / "blog.html").write_text(blog_html(posts), encoding="utf-8")
    (site / "index.html").write_text(
        index_html([entry_for(p) for p in posts[:5]], extra='<p id="top">top</p>\n'),
        encoding="utf-8",
    )
    (site / "about.html").write_text(
        page('<a href="index.html#top">a</a>'), encoding="utf-8"
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert link_lines(lines) == []


def test_link_check_reports_under_the_page_holding_the_link(tmp_path, capsys):
    posts = six_posts()
    site = make_site(tmp_path / "s", posts, [entry_for(p) for p in posts[:5]])
    (site / "about.html").write_text(
        page('<a href="blog.html#p1">fine</a>'), encoding="utf-8"
    )
    (site / "contact.html").write_text(
        page('<a href="about.html#nowhere">x</a>'), encoding="utf-8"
    )
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == [
        "ok   about.html",
        "ok   blog.html",
        "FAIL contact.html",
        problem('broken link: about.html#nowhere (no id="nowhere" in about.html)'),
        "ok   index.html",
    ]


def test_parser_reads_attributes_without_values(tmp_path, capsys):
    posts = six_posts()
    site = make_site(tmp_path / "s", posts, [entry_for(p) for p in posts[:5]])
    (site / "about.html").write_text(
        page("<p id>bare</p><p id>bare</p><a href>none</a><input disabled>"),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert "ok   about.html" in lines


def test_pages_are_read_as_utf8_whatever_the_locale(tmp_path, capsys):
    posts = six_posts()
    posts[0]["title"] = "Café → notes"
    site = make_site(tmp_path / "s", posts)
    saved = locale.setlocale(locale.LC_CTYPE)
    locale.setlocale(locale.LC_CTYPE, "C")
    try:
        code, lines = run(site, capsys)
    finally:
        locale.setlocale(locale.LC_CTYPE, saved)
    assert code == 0
    assert lines == ["ok   blog.html", "ok   index.html"]


def test_inline_markup_in_a_title_compares_as_its_text(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    posts[0]["title"] = "Post <em>one</em>"
    code, lines = run(make_site(tmp_path / "s", posts, entries), capsys)
    assert code == 0
    assert recent_lines(lines) == []


def test_external_image_does_not_end_the_image_check(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    (site / "a.html").write_text(
        page(
            '<img src="https://example.com/x.png" alt="x" width="1" height="1">\n'
            '<img src="images/missing.png" alt="m" width="1" height="1">'
        ),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == ["FAIL a.html", problem("image not found: images/missing.png")]


def test_image_path_starting_with_capital_x_resolves(tmp_path, capsys):
    site = tmp_path / "s"
    (site / "Xrays").mkdir(parents=True)
    (site / "Xrays" / "a.png").write_bytes(b"png")
    (site / "a.html").write_text(
        page('<img src="/Xrays/a.png" alt="a" width="1" height="1">'),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   a.html"]


def test_link_to_page_starting_with_capital_x_resolves(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    (site / "Xmas.html").write_text(page('<p id="top">top</p>'), encoding="utf-8")
    (site / "a.html").write_text(
        page('<a href="Xmas.html#top">a</a> <a href="/Xmas.html#top">b</a>'),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   Xmas.html", "ok   a.html"]


def test_fragment_is_everything_after_the_first_hash(tmp_path, capsys):
    site = tmp_path / "s"
    site.mkdir()
    (site / "a.html").write_text(
        page('<p id="a#b">x</p><a href="a.html#a#b">self</a>'), encoding="utf-8"
    )
    code, lines = run(site, capsys)
    assert code == 0
    assert lines == ["ok   a.html"]


def test_index_reports_its_own_problems_beside_recent_posts(tmp_path, capsys):
    posts = six_posts()
    entries = [entry_for(p) for p in posts[:5]]
    entries[0]["title"] = "Post one renamed"
    site = make_site(tmp_path / "s", posts)
    (site / "index.html").write_text(
        index_html(entries, extra='<a href="blog.html#nope">x</a>\n'),
        encoding="utf-8",
    )
    code, lines = run(site, capsys)
    assert code == 1
    assert lines == [
        "ok   blog.html",
        "FAIL index.html",
        problem('broken link: blog.html#nope (no id="nope" in blog.html)'),
        problem(
            'recent post 1: title is "Post one renamed", expected "Post one" (blog.html#p1)'
        ),
    ]


def test_link_outside_scope_does_not_end_the_link_check(tmp_path, capsys):
    about = page('<a href="https://example.com/">x</a> <a href="blog.html#nope">y</a>')
    code, lines = run(make_site(tmp_path / "s", pages={"about.html": about}), capsys)
    assert code == 1
    assert link_lines(lines) == [
        problem('broken link: blog.html#nope (no id="nope" in blog.html)')
    ]
