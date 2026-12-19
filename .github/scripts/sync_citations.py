"""Compare each replication repository's CITATION.cff with the catalog.

The catalog is the only source. Each repository holds a generated copy because
GitHub reads CITATION.cff from the repository itself. Without --write this
reads the public copies and exits 1 if any is missing or stale; --write DIR
writes DIR/<owner>/<repo>/CITATION.cff for pushing.
"""

import argparse
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from research_catalog import citation_files, load_catalog


def published(repo):
    url = f"https://raw.githubusercontent.com/{repo}/HEAD/CITATION.cff"
    request = Request(url, headers={"User-Agent": "research-citation-sync"})
    try:
        with urlopen(request, timeout=30) as response:
            return response.read().decode()
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, metavar="DIR")
    args = parser.parse_args()
    files = citation_files(load_catalog())
    if args.write:
        for repo, text in files.items():
            path = args.write / repo / "CITATION.cff"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        print(f"Wrote {len(files)} files under {args.write}")
        return
    drift = []
    for repo, text in sorted(files.items()):
        current = published(repo)
        if current != text:
            drift.append((repo, "missing" if current is None else "stale"))
    for repo, state in drift:
        print(f"{state}: https://github.com/{repo}/blob/HEAD/CITATION.cff")
    print(f"{len(files) - len(drift)} of {len(files)} CITATION.cff files match.")
    sys.exit(1 if drift else 0)


if __name__ == "__main__":
    main()
