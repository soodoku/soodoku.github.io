"""Compare repository titles and descriptions with the catalog.

The catalog is the only source. For a software entry with a ``tagline``, the
entry's ``title`` is the README's H1, and the ``tagline`` is the repository's
GitHub description and, for a Python package, the ``description`` in
pyproject.toml. For a paper with a ``publication``, each replication
repository's GitHub description names the paper, its venue and its year.
Without --set-descriptions this reads the public copies and exits 1 if any
differs. --set-descriptions also sets each stale GitHub description from the
catalog; README and pyproject.toml changes go through a pull request in the
package's own repository.

Requires an authenticated gh CLI, because GitHub's anonymous rate limit is too
low for one request per repository.
"""

import argparse
import base64
import json
import re
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor

from research_catalog import load_catalog

GITHUB_REPO = re.compile(r"https://github\.com/([^/]+/[^/#?]+)/?$")
FENCE = re.compile(r"^\s*(```|~~~)")
ATX_H1 = re.compile(r"^#\s+(\S.*?)\s*#*\s*$")
SETEXT_H1 = re.compile(r"^=+\s*$")
RST_ADORNMENT = re.compile(r"^([=\-~^\"'`#*+:.])\1*\s*$")


def code_repository(entry):
    """Return the entry's GitHub repository as owner/name, or None."""
    primary = entry["primary_resource"]
    resources = [r for r in entry["resources"] if r["id"] == primary]
    resources += [r for r in entry["resources"] if r.get("role") == "code"]
    for resource in resources:
        match = GITHUB_REPO.match(resource.get("url", ""))
        if match:
            return match.group(1)
    return None


def replication_repositories(entry):
    """Return the GitHub repositories the entry lists as replication material."""
    repos = []
    for resource in entry["resources"]:
        match = GITHUB_REPO.match(resource.get("url", ""))
        if resource.get("role") == "replication" and match:
            repos.append(match.group(1))
    return repos


def paper_description(entry):
    """Return the GitHub description for a published paper's replication repo."""
    publication = entry["publication"]
    source = ", ".join(
        str(part)
        for part in (publication["venue"], publication.get("year"))
        if part is not None
    )
    title = entry["title"]
    return f'Replication materials for "{title}" ({source})'


def readme_title(text, rst=False):
    """Return the README's first title, outside Markdown code blocks.

    Markdown titles are an ATX ``#`` heading or a line underlined with ``=``.
    A reStructuredText title is a line underlined in full with one punctuation
    character.
    """
    underline = RST_ADORNMENT if rst else SETEXT_H1
    lines = text.splitlines()
    fenced = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = None if rst else ATX_H1.match(line)
        if match:
            return match.group(1)
        following = lines[i + 1] if i + 1 < len(lines) else ""
        if (
            line.strip()
            and not line.lstrip().startswith(("<", "[", "!", ".."))
            and underline.match(following)
            and len(following.strip()) >= len(line.strip())
        ):
            return line.strip()
    return None


def drift(entry, readme, description, pyproject):
    """List how the public copies differ from the catalog entry.

    ``readme`` is a (file name, text) pair or None; ``pyproject`` is the text
    of pyproject.toml or None when the repository has none.
    """
    problems = []
    title = None
    if readme is not None:
        name, text = readme
        title = readme_title(text, rst=name.lower().endswith(".rst"))
    if title != entry["title"]:
        problems.append(("README title", title, entry["title"]))
    if description != entry["tagline"]:
        problems.append(("GitHub description", description, entry["tagline"]))
    if pyproject is not None:
        summary = tomllib.loads(pyproject).get("project", {}).get("description")
        if summary is not None and summary != entry["tagline"]:
            problems.append(("pyproject description", summary, entry["tagline"]))
    return problems


def gh_api(path, *args):
    result = subprocess.run(
        ["gh", "api", path, *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        if "HTTP 404" in result.stderr:
            return None
        raise RuntimeError(f"gh api {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def file_text(repo, path):
    found = gh_api(f"repos/{repo}/contents/{path}")
    return None if found is None else base64.b64decode(found["content"]).decode()


def readme(repo):
    found = gh_api(f"repos/{repo}/readme")
    if found is None:
        return None
    return found["name"], base64.b64decode(found["content"]).decode()


def set_description(repo, text):
    gh_api(f"repos/{repo}", "--method", "PATCH", "-f", f"description={text}")


def expected_descriptions(entries):
    """Map each checked repository to its catalog entry and description.

    Raises ValueError if two entries claim one repository, because the
    repository can have only one description.
    """
    expected = {}
    problems = []

    def claim(repo, entry, description):
        if repo in expected:
            raise ValueError(
                f"{repo} is claimed by {expected[repo][0]['id']} and {entry['id']}"
            )
        expected[repo] = (entry, description)

    for entry in entries:
        if entry["kind"] == "software" and "tagline" in entry:
            repo = code_repository(entry)
            if repo is None:
                problems.append(f"{entry['id']}: no GitHub code repository")
            else:
                claim(repo, entry, entry["tagline"])
        elif entry["kind"] == "paper" and "publication" in entry:
            for repo in replication_repositories(entry):
                claim(repo, entry, paper_description(entry))
    return expected, problems


def check(repo, entry, description):
    """Return the differences between one repository and the catalog."""
    about = gh_api(f"repos/{repo}")
    if about is None:
        return None
    if entry["kind"] == "paper":
        found = about["description"]
        if found == description:
            return []
        return [("GitHub description", found, description)]
    return drift(
        entry,
        readme(repo),
        about["description"],
        file_text(repo, "pyproject.toml"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set-descriptions", action="store_true")
    args = parser.parse_args()
    expected, missing = expected_descriptions(load_catalog()["entries"])
    for problem in missing:
        print(problem)
    stale = len(missing)
    repos = sorted(expected)
    # Each repository needs up to three API calls; running them one after
    # another took about 100 seconds for the software entries alone.
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda repo: check(repo, *expected[repo]), repos)
    for repo, problems in zip(repos, results):
        if problems is None:
            print(f"{repo}: repository not found")
            stale += 1
            continue
        for field, found, wanted in problems:
            if field == "GitHub description" and args.set_descriptions:
                set_description(repo, wanted)
                print(f"{repo}: set GitHub description to {wanted!r}")
                continue
            print(f"{repo}: {field} is {found!r}; catalog has {wanted!r}")
        if any(
            field != "GitHub description" or not args.set_descriptions
            for field, _, _ in problems
        ):
            stale += 1
    total = len(repos) + len(missing)
    print(f"{total - stale} of {total} repositories match the catalog.")
    sys.exit(1 if stale else 0)


if __name__ == "__main__":
    main()
