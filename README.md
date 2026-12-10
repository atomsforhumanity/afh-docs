# afh-docs

The shared documentation setup of Atoms for Humanity's Python packages. Every site
looks and behaves the same:

- **[Zensical](https://zensical.org)** builds it (the successor of Material for MkDocs),
  at a version pinned here, so all sites upgrade together.
- **One look:** the theme, palette and banner live in this package, not in each site.
- **For agents:** every site publishes `/llms.txt`, `/llms-full.txt`, a Markdown copy
  of each page (`<page>/index.md`) and, where a package has them, the JSON Schemas of
  its models (`/<version>/schemas/<Name>.json`).
- **Versioned:** one copy per minor series (`0.2/`, `0.3/`, ...), `latest/` for the
  newest release (the root redirects there) and `next/` for the development branch,
  with a version selector.
- **Checked:** a build fails if a nav page wasn't produced, a relative link leads
  nowhere, or a required setting is missing.
- **Published** to the repository's `gh-pages` branch, served by GitHub Pages at
  `https://<name>.docs.afh.org/`.

## Use it in a project

1. Add afh-docs to the project's `docs` dependency group, pinned to a tag:

    ```toml
    [dependency-groups]
    docs = ["afh-docs"]

    [tool.uv.sources]
    afh-docs = { git = "https://github.com/atomsforhumanity/afh-docs", tag = "v0.1.0" }
    ```

    It brings Zensical and mkdocstrings-python. Add what only your site uses (for
    example `markdown-include`, `markdown-exec`) beside it.

    A compiled package (Rust through pyo3, say) needn't build in the docs job: make the
    docs project a non-package (`[tool.uv] package = false`) whose `docs` group installs
    the released wheel from PyPI, and let mkdocstrings inspect it (no `paths`), or ship
    `.pyi` stubs, which it reads without importing. linus works this way.

2. Write `mkdocs.yml` at the project root. A minimal one:

    ```yaml
    INHERIT: .afh-docs/base.yml   # theme, palette, banner, version selector
    site_name: qcstore            # the package's name
    site_url: !ENV [DOCS_SITE_URL, "https://qcstore.docs.afh.org/"]
    repo_url: https://github.com/atomsforhumanity/qcstore
    edit_uri: edit/next/docs/
    site_author: Colton Hicks

    markdown_extensions:          # lists don't merge with the base: list them all
      - toc:
          permalink: true
      - admonition
      - pymdownx.details
      - pymdownx.superfences
      - pymdownx.highlight
      - pymdownx.extra

    plugins:
      - search
      - autorefs
      - llmstxt:
          full_output: llms-full.txt
          sections:               # every nav page must be in one
            Guide:
              - index.md
              - design.md
            API:
              - api/*.md
      - mkdocstrings:
          handlers:
            python:
              paths: [src]

    nav:
      - Home: index.md
      - Design: design.md
      - API:
          - Store: api/store.md
    ```

    `afh-docs check` lists what's missing. Don't set the theme's name, variant or
    palette; pick the site's color with `extra: afh: color: green` (default blue).
    Other theme keys merge with the base's, but a list (such as `features`) replaces
    the base's: leave it out to look like the other sites.

3. Add the generated paths to `.gitignore`: `/site` and, if you use them, the schemas
   (`docs/schemas/`) and the pages written from notebooks (see below). `.afh-docs/`
   ignores itself.

4. Replace the Docs workflow with a call to the shared one
   (`.github/workflows/docs.yaml`):

    ```yaml
    name: Docs
    on:
      push:
        branches: [next]
        tags: ["[0-9]+.[0-9]+.[0-9]+"]
      pull_request:
      workflow_dispatch:
        inputs:
          version:
            description: "Deploy as this version (e.g. 0.2); empty: next, from next"
            required: false
            default: ""
    jobs:
      docs:
        uses: atomsforhumanity/afh-docs/.github/workflows/docs.yaml@v0.1.0
        with:
          version: ${{ inputs.version || '' }}
        permissions:
          contents: write # push to gh-pages
    ```

    | event | what is deployed |
    |---|---|
    | final release tag `X.Y.Z` | `X.Y/`; `latest/` moves to it if it is the newest release |
    | push to `next` (or a manual run on it) | `next/` |
    | manual run with `version` | that version, from the branch it runs on |
    | pull request, pre-release tag | nothing: a strict build and the checks |

    Inputs: `group` (the dependency group, default `docs`), `python` (default
    `3.12`), `dev-branch` (default `next`), `version`.

5. GitHub Pages serves the `gh-pages` branch at `<name>.docs.afh.org` (a `CNAME` file
   on the branch, which deploys keep).

## Commands

Run from the site's root, in its docs environment (`uv run --group docs afh-docs ...`):

| command | does |
|---|---|
| `afh-docs serve` | a live preview |
| `afh-docs build [--version V]` | a strict build into `site/` (at `<site_url>V/`), then the checks |
| `afh-docs check` | the checks: mkdocs.yml, and the built site if there is one |
| `afh-docs deploy --version V [--latest if-newest\|always\|never]` | publish `site/` as `V` on `gh-pages` |
| `afh-docs ci` | what the workflow runs: build, and deploy what the GitHub event calls for |

`build` and `serve` first write `.afh-docs/` (the shared `base.yml` and theme
overrides), the pages from notebooks and the schemas. `deploy` refuses a site that
wasn't built for its version (its llms.txt would link to the wrong URLs).

A project that can't run the workflow (one whose public repository only receives
release cuts, say) runs the same two commands by hand:
`afh-docs build --version 0.1 && afh-docs deploy --version 0.1`.

## JSON Schemas

List the models in `mkdocs.yml`; a build writes `docs/schemas/<Name>.json`:

```yaml
extra:
  afh:
    schemas:
      ProgramInput: qcdata:ProgramInput   # a pydantic model (model_json_schema)
      Settings: linus:settings_schema     # or a callable returning a dict
```

## Notebooks

Zensical has no notebook plugin, and it skips `mknotebooks` without a warning. A build
writes `name.md` beside each `docs/**/name.ipynb`, with the outputs the notebook saved
(HTML as it is, images inline, text in code blocks). Name the `.md` in the nav, and list
the generated pages in `.gitignore`. A Markdown file that afh-docs didn't write is never
overwritten.

## The gh-pages layout

```
versions.json      mike's format (the version selector reads it)
index.html         redirects to latest/
latest/            a full copy of the newest release
0.2/ 0.1/ next/    one directory per version
llms.txt llms-full.txt objects.inv 404.html   copies of latest's
CNAME .nojekyll
```

A site published before versioning (pages at the root) turns into redirects to the
same paths under `latest/` with the first deploy that sets `latest/`, so old links
keep working.

## Changing the shared setup

By pull request here, then a tag (`vX.Y.Z`). Projects move to it by changing the tag in
their `tool.uv.sources` and their workflow's `uses:` line. Raising the Zensical pin is a
new minor version; read Zensical's changelog for removed or changed settings first.
