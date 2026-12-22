# Research catalog

Edit `catalog.json`, then regenerate the pages:

```sh
python -m pip install -r .github/scripts/requirements.txt
python .github/scripts/research_catalog.py
```

Run commands from the repository root. Commit the catalog and the generated
`research/index.html`, `research/swipe.html`, `research/<id>/index.html` (for all
catalog entries), `sitemap.xml`, and `llms.txt`.
GitHub Pages serves that HTML directly; it needs no build service. CI rejects
edits that leave any generated file out of date.
The page shell lives in `page.template.html` (and `entry.template.html` for
dedicated entry pages); shared styling stays in `/style.css`.

The index and swipe feed open by subject. To share a view filtered by output
type, append `?type=paper`, `?type=software`,
`?type=analysis`, or `?type=dataset`. Both views use the entry's `kind` and keep
its subject placement. Without JavaScript, both show the complete catalog.

The same command also writes `research/swipe.html`, a phone-first feed with one
card per entry (each entry once, at its first position in `sections`). Its shell,
CSS, and the small script for topic chips and the card counter live in
`swipe.template.html`; the feed itself scrolls and snaps without JavaScript. The
main page links to the feed on narrow screens. Section navigation works without JavaScript.

To publish a top-level category at `/research/<section-id>/`, add a
`program_page` object to that section in `catalog.json`. Its `description`
is the opening paragraph and search description. The optional `body` is an
array of Markdown blocks. The Missing Women comparison uses an HTML table
to retain its caption and row headers. Set `list_title` to customize the
heading above the entries. Each placement’s optional `study_group` sets its
subheading. The generator builds the overview from `program.template.html`,
lists it in the sitemap, and links its entries back through their breadcrumbs.

## Entries, resources, and sections

The catalog uses JSON Schema, plus validation for references and sync destinations.

- **Entries** identify the main output a reader will find. Use `paper` for a standalone
  manuscript, `analysis` for findings or ratings presented directly on a site or
  in a repository, `dataset` for records published for reuse, `software` for a
  tool someone can run (including packages, GitHub Actions, and web apps), and
  `blog` for a blog post. An analysis can link to its data and code. Each entry has
  a stable `id`, a `kind`, a `title`, a `primary_resource`, and a list of resources.
  Every software entry requires `software_type`. Choose the form a reader uses:
  `package` 📦, GitHub `action` ⚙️, `app` 📱, standalone `script` or notebooks 📜,
  or `theme` 🎨. Use the declared package name from its Python or R package metadata in titles and prose, including its capitalization.
  A secondary resource can specify its own `software_type`, including a package
  linked from a paper. The renderer supplies the icon on each catalog view.
  Set optional `first_published` to the verified date the work first became public
  (YYYY-MM-DD). A browser shows 🌱 from that UTC date until its three-month
  anniversary, clamped to the last day of the month. Use the earliest documented
  public release of the work (UTC). A later revision does not restart the clock. Omit unknown dates.
  Keep IDs stable when renaming work. `related_entries` can reference other entries
  without copying their records; the generator adds links to those entries.
  Optional `coauthors` is an ordered list of collaborators, excluding Gaurav Sood.
  Use `site_author_position` when Gaurav appears after a coauthor in the byline
  (for example, `3` for third author). Omit `coauthors` for solo work. The generator places credits directly below the title,
  using “With Alice Smith.”, “With Alice Smith and Bob Jones.”, or
  “With Alice Smith, Bob Jones, and Carol Lee.” Preserve the existing name order.
  Optional `publication` is a rich-text array containing the citation, including
  any volume, issue, pages, or publisher. End the citation with a period. It
  renders on its own line after the credits and before supporting resources.
  For published work, link the title to the author manuscript when available.
  Put the publisher’s DOI or publication page in `publication_url` so readers
  can reach the version of record from the journal or book citation.
- **Resources** have an ID local to their entry, a URL, a kind (such as `pdf` or
  `repository`), and a role (such as `manuscript`, `replication`, `blog`, or `press`).
  The primary resource uses the entry title as its label; other resources have
  their own `label`. Set `new_tab` to open a link in a new tab.
- **Sections** define the category hierarchy and display order. Their ordered
  `children` contain either nested sections or `{"entry": "entry-id"}` references.
  Every entry must appear in a section. An entry can appear in more than one.

`summary`, `description`, and `publication` are rich-text arrays. Strings are
escaped as text; `{"resource": "resource-id"}` inserts a link from the entry's
resources. A small set of formatting nodes preserves citations, emphasis, and
line breaks. For example:

```json
{
  "id": "example-analysis",
  "kind": "analysis",
  "title": "Example Analysis",
  "primary_resource": "code",
  "resources": [
    {
      "id": "code",
      "kind": "repository",
      "role": "code",
      "url": "https://github.com/owner/project"
    },
    {
      "id": "blog",
      "kind": "webpage",
      "role": "blog",
      "label": "Introduction to the analysis",
      "url": "https://example.org/introduction"
    }
  ],
  "summary": [
    {"resource": "code"},
    {"tag": "br"},
    {"resource": "blog"}
  ],
  "description": ["What the analysis finds."]
}
```

Keep credits in `coauthors` and citations in `publication`, rather than embedding
them in `summary`. For example, `"coauthors": ["Alice Smith", "Bob Jones"]` and
`"publication": [{"tag": "i", "children": ["Journal Name"]}, ", 2026."]`.
Resource URLs and primary titles each have one authoritative field. Formatting
nodes allow `br`, `span`, `i`, `p`, `b`, `em`, `strong`, `sup`, and `sub`, and the table elements `table`, `thead`, `tbody`, `tr`, `th`, and `td`; non-break
nodes use a `children` array. Only the `highlight`, `entry-icon`, and `resource-links`
span classes and the `paper-toggle` entry class are supported.
Use a `resource-links` span containing resource references to group RELATED or
PRESS links; CSS supplies separators and stacks the links on narrow screens.
Arbitrary HTML is not accepted.

## Paper synchronization

A resource is synchronized only when it has an explicit `source`:

```json
{
  "id": "manuscript",
  "kind": "pdf",
  "role": "manuscript",
  "url": "papers/downloads_are_cheap.pdf",
  "source": {
    "repo": "recite/softverse",
    "ref": "main",
    "path": "paper/softverse.pdf"
  }
}
```

Each distinct local `papers/*.pdf` in the catalog needs either a verified
`source` or a `sync_note` explaining why the website maintains that edition
manually. Record this once per file, even if several entries link to it. A
replication repository can hold code, an older or anonymous draft, or a
separate reanalysis. Check the upstream PDF's title, byline, edition, and
appendices before mapping it. For PDFs kept in GitHub, serve a copy under
`research/papers/` and map it to the repository file. GitHub’s raw host serves
PDFs as generic binary downloads. The site serves them as `application/pdf`,
which lets readers use their browser’s PDF viewer.

The workflow reports how many PDFs it compared and lists every manual file
with its reason. The catalog check catches a newly added local PDF without
either designation.

Install Poppler (`brew install poppler` on macOS or `apt-get install poppler-utils`
on Debian/Ubuntu) for PDF validation and text extraction. Preview updates with:

```sh
python .github/scripts/sync_papers.py --report /tmp/paper-updates.md
```

Add `--apply` to replace local copies. The script resolves each repository/ref to
a commit, downloads its mapped PDFs, removes the site author’s email from text,
links, and metadata, validates the PDFs, and compares first-page text.
The public copy keeps coauthors’ contact information. A file that needs no
contact removal retains its original bytes.
It stages all downloads before replacing any local files, so a download or PDF
validation failure leaves the existing files intact. It does not infer which
version is newer from timestamps, and a changed PDF may still be an older draft.

The **Sync papers** workflow runs Mondays at 13:23 UTC, on relevant pushes to
`main`, or through **Run workflow**. It maintains one PR on
`automation/sync-papers`. Review the source commits, page counts, first-page diffs,
and full PDFs before merging. Check for anonymous drafts and update catalog titles
or abstracts if the paper changed. The workflow does not merge or publish a PR.

GitHub's **Allow GitHub Actions to create and approve pull requests** repository
setting must be enabled. The workflow uses the repository token with write access
only in the sync job. It does not approve PRs. PRs created using `GITHUB_TOKEN` do
not trigger additional push/PR workflows; validation runs before the bot creates
the PR. If fresh PR checks are required, close and reopen that PR manually.

## Repository titles and descriptions

A software entry's `title` is the H1 of its repository's README, in the form
`name: what it does`. Its optional `tagline` is one sentence used as the
repository's GitHub description and, for a Python package, the `description`
in pyproject.toml (the PyPI summary). The catalog is the source for both:

```sh
python .github/scripts/sync_repo_metadata.py                     # report drift
python .github/scripts/sync_repo_metadata.py --set-descriptions  # also fix GitHub descriptions
```

A published paper's replication repository gets the description
`Replication materials for "<title>" (<venue>, <year>)`, built from the
entry's `title` and `publication`. This covers every resource with the
`replication` role on an entry that has a `publication`, preprints included;
related repositories, such as a package the paper uses, keep their own
descriptions. A repository claimed by two entries is an error.

The check covers these entries and exits 1 on any difference.
It needs an authenticated `gh` CLI. `--set-descriptions` sets GitHub
descriptions directly; README and pyproject.toml changes go through a pull
request in the package's repository. The **Sync papers** workflow runs the
check on `main` in its own job, so drift does not block paper syncing.

## Local checks

```sh
python -m black --check .github/scripts
python -m isort --check-only --profile black .github/scripts
python -m flake8 --max-line-length=88 --extend-ignore=E203 .github/scripts
python .github/scripts/research_catalog.py --check
python -m unittest discover -s .github/scripts -p 'test_*.py' -v
codespell --check-hidden
```

The tests use local PDF fixtures and mock network requests. They cover generation,
invalid references, unsafe destinations, dry runs, repeated runs, corrupt PDFs,
and failure before replacement. They do not require a GitHub token or network.
