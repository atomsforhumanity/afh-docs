import json
import shutil
import subprocess
from pathlib import Path

import pytest

from afh_docs import deploy
from afh_docs.__main__ import main
from afh_docs.check import broken_links, config_problems
from afh_docs.config import Site, page_html
from afh_docs.notebooks import convert

EXAMPLE = Path(__file__).parent / "example"


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root)
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    monkeypatch.delenv("DOCS_SITE_URL", raising=False)
    for name in ("GITHUB_ACTIONS", "GITHUB_EVENT_NAME", "GITHUB_REF"):
        monkeypatch.delenv(name, raising=False)
    return root


def build(site: Path, *args: str) -> Path:
    assert main(["-f", str(site / "mkdocs.yml"), "build", *args]) == 0
    return site / "site"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def remote(tmp_path: Path, site: Path) -> Path:
    """A bare remote, and the site's root as a clone of it."""
    bare = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", str(bare), cwd=tmp_path)
    git("init", "--quiet", cwd=site)
    git("config", "user.name", "Test", cwd=site)
    git("config", "user.email", "test@example.org", cwd=site)
    git("remote", "add", "origin", str(bare), cwd=site)
    return bare


def pages(bare: Path, tmp_path: Path) -> Path:
    out = tmp_path / "checkout"
    shutil.rmtree(out, ignore_errors=True)
    git("clone", "--quiet", "--branch", "gh-pages", str(bare), str(out), cwd=tmp_path)
    return out


def publish(site: Path, version: str, *args: str) -> None:
    main(["-f", str(site / "mkdocs.yml"), "build", "--version", version])
    deploy_args = ["-f", str(site / "mkdocs.yml"), "deploy", "--version", version]
    assert main([*deploy_args, *args]) == 0


def test_a_build_has_the_shared_look_the_llms_files_schemas_and_notebooks(site):
    out = build(site)
    assert (site / ".afh-docs" / ".gitignore").read_text() == "*\n"
    index = (out / "index.html").read_text()
    assert 'data-md-color-primary="blue"' in index
    assert "navigation.tabs" in index
    assert '"provider":"mike"' in index
    assert "These docs are for a version other than the latest release" in index
    assert 'class="admonition note"' in index
    llms = (out / "llms.txt").read_text()
    assert "https://example.docs.afh.org/guide/index.md" in llms
    assert "Back [home]" in (out / "llms-full.txt").read_text()
    assert (out / "guide" / "index.md").exists()
    schema = json.loads((out / "schemas" / "Thing.json").read_text())
    assert schema["title"] == "Thing"
    notebook = (out / "notebook" / "index.html").read_text()
    assert '<div id="viewer">' in notebook and "var x = 1 < 2;" in notebook
    assert "hi" in notebook


def test_a_site_picks_its_color(site):
    config = site / "mkdocs.yml"
    text = config.read_text().replace("  afh:\n", "  afh:\n    color: deep purple\n")
    config.write_text(text)
    index = (build(site) / "index.html").read_text()
    assert 'data-md-color-primary="deep-purple"' in index
    config.write_text(text.replace("deep purple", "mauve"))
    assert any("mauve" in p for p in config_problems(Site.load(config)))


def test_a_version_builds_at_its_own_url(site):
    out = build(site, "--version", "0.3")
    assert (
        "https://example.docs.afh.org/0.3/guide/index.md"
        in (out / "llms.txt").read_text()
    )


def test_the_checks_name_what_a_site_lacks(site):
    config = site / "mkdocs.yml"
    text = config.read_text()
    config.write_text(
        text.replace("INHERIT: .afh-docs/base.yml\n", "")
        .replace("          - notebook.md\n", "")
        .replace("  - admonition\n", "")
    )
    problems = config_problems(Site.load(config))
    assert any("INHERIT" in p for p in problems)
    assert any("notebook.md is in no llmstxt section" in p for p in problems)
    assert any("admonition" in p for p in problems)
    with pytest.raises(SystemExit, match=r"Problems in mkdocs\.yml"):
        build(site)


def test_a_notebook_in_the_nav_must_be_named_by_its_page(site):
    config = site / "mkdocs.yml"
    config.write_text(config.read_text().replace("notebook.md", "notebook.ipynb"))
    assert any("name the page" in p for p in config_problems(Site.load(config)))


def test_a_markdown_file_is_never_overwritten_by_a_notebook(site):
    (site / "docs" / "notebook.md").write_text("# Mine\n")
    with pytest.raises(SystemExit, match="was not generated"):
        build(site)


def test_broken_relative_links_are_found(site):
    out = build(site)
    page = out / "guide" / "index.html"
    page.write_text(
        page.read_text() + '<a href="../nowhere/">x</a><a href="../../up/">y</a>'
    )
    problems = broken_links(out)
    assert problems == [
        "guide/index.html links to ../nowhere/, which is not in the site."
    ]


def test_notebook_conversion_fences_and_outputs():
    text = convert(
        {
            "cells": [
                {"cell_type": "code", "source": "x = '```'", "outputs": []},
                {
                    "cell_type": "code",
                    "source": "",
                    "outputs": [
                        {"output_type": "display_data", "data": {"image/png": "AAAA\n"}}
                    ],
                },
            ]
        },
        "n.ipynb",
    )
    assert "````python\nx = '```'\n````" in text
    assert 'src="data:image/png;base64,AAAA"' in text


def test_page_html():
    assert page_html("index.md") == "index.html"
    assert page_html("api/index.md") == "api/index.html"
    assert page_html("api/store.md") == "api/store/index.html"


def test_series():
    assert deploy.series("0.2.3") == "0.2"
    assert deploy.series("v1.10.0") == "1.10"
    assert deploy.series("0.3.0a1") is None


def test_versions_aliases_and_the_root(site, remote, tmp_path):
    publish(site, "0.1")
    out = pages(remote, tmp_path)
    versions = json.loads((out / "versions.json").read_text())
    assert versions == [{"version": "0.1", "title": "0.1", "aliases": ["latest"]}]
    assert "latest/" in (out / "index.html").read_text()
    assert (out / "latest" / "llms.txt").read_text() == (out / "llms.txt").read_text()
    assert (out / ".nojekyll").exists()

    publish(site, "next")
    publish(site, "0.2")
    publish(site, "0.1")  # a patch of an older series: latest stays
    out = pages(remote, tmp_path)
    versions = json.loads((out / "versions.json").read_text())
    assert [(v["version"], v["aliases"]) for v in versions] == [
        ("next", []),
        ("0.2", ["latest"]),
        ("0.1", []),
    ]
    assert versions[0]["title"] == "next (unreleased)"
    assert "/0.2/" in (out / "latest" / "llms.txt").read_text()
    assert "/0.2/" in (out / "llms.txt").read_text()


def test_an_unversioned_site_becomes_redirects(site, remote, tmp_path):
    seed = tmp_path / "seed"
    (seed / "design").mkdir(parents=True)
    (seed / "design" / "index.html").write_text("old design")
    (seed / "index.html").write_text("old home")
    (seed / "sitemap.xml").write_text("old")
    (seed / "assets").mkdir()
    (seed / "assets" / "x.js").write_text("old")
    (seed / "CNAME").write_text("example.docs.afh.org\n")
    git("init", "--quiet", "-b", "gh-pages", cwd=seed)
    git("add", ".", cwd=seed)
    git(
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@e.org",
        "commit",
        "-qm",
        "old",
        cwd=seed,
    )
    git("push", "--quiet", str(remote), "gh-pages", cwd=seed)

    publish(site, "next")  # no latest yet: the old site stays
    out = pages(remote, tmp_path)
    assert (out / "design" / "index.html").read_text() == "old design"

    publish(site, "0.1")
    out = pages(remote, tmp_path)
    assert "../latest/design/" in (out / "design" / "index.html").read_text()
    assert "latest/" in (out / "index.html").read_text()
    assert not (out / "sitemap.xml").exists() and not (out / "assets").exists()
    assert (out / "CNAME").read_text() == "example.docs.afh.org\n"
    assert not (out / "0.1" / "CNAME").exists()


def test_deploy_refuses_a_site_built_for_another_version(site, remote):
    build(site, "--version", "0.1")
    with pytest.raises(SystemExit, match=r"not built for 0\.2"):
        main(["-f", str(site / "mkdocs.yml"), "deploy", "--version", "0.2"])


@pytest.mark.parametrize(
    ("event", "ref", "deployed"),
    [
        ("push", "refs/tags/0.4.1", "0.4"),
        ("push", "refs/tags/0.4.1rc1", None),
        ("push", "refs/heads/next", "next"),
        ("pull_request", "refs/pull/3/merge", None),
    ],
)
def test_ci_deploys_what_the_event_calls_for(site, monkeypatch, event, ref, deployed):
    calls = []
    monkeypatch.setattr(deploy, "publish", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_REF", ref)
    assert main(["-f", str(site / "mkdocs.yml"), "ci"]) == 0
    assert [c[0][1] for c in calls] == ([deployed] if deployed else [])
