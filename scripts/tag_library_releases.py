#!/usr/bin/env python3
"""
Tag this repository's main branch at each datajoint-python release.

For every published datajoint-python release, the docs tag of the same name
(e.g., v2.3.4) marks the docs for that version: the last commit on main before
the release's cutoff. The cutoff is GRACE_DAYS after the release was published,
or the publish time of the next tagged release if that comes sooner. The grace
window takes in the release's own notes, which usually land on main shortly
after the library is published; stopping at the next release keeps that
release's docs out.

A release is tagged once its cutoff has passed. Until then the script reports
it as waiting, so a tag is placed only when it is final.

A tag can be placed on a chosen commit instead, through OVERRIDES_FILE: a JSON
object mapping a tag to a commit on main, e.g. {"v2.3.6": "801559c2"}. An
override applies at once and moves the tag if it already exists elsewhere. Add
one through a pull request when a release's notes land after its cutoff.

A release is tagged only if it was the newest version at its publish time.
Maintenance releases of an older line (e.g., 0.14.x published after 2.0) are
skipped, because main documented the newer line when they shipped. Releases
before MIN_VERSION predate the documentation on main.

Apart from overrides, existing tags are never moved, so the script is safe to
rerun; the first run backfills every eligible release.

Usage:
    python scripts/tag_library_releases.py [--dry-run]

Requires the GitHub CLI (gh), authenticated, and full history of main.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

LIBRARY_REPO = "datajoint/datajoint-python"
MIN_VERSION = (2, 0, 0)
GRACE_DAYS = 7
OVERRIDES_FILE = Path(__file__).with_name("library_release_tag_overrides.json")
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def run(*args: str) -> str:
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()
    except subprocess.CalledProcessError as e:
        print(f"error: {' '.join(args)} exited with {e.returncode}", file=sys.stderr)
        if e.stderr:
            print(e.stderr.strip(), file=sys.stderr)
        raise


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def library_releases() -> list[tuple[str, tuple[int, int, int], datetime]]:
    """Published, non-prerelease releases as (tag, version, published_at), oldest first."""
    out = run(
        "gh", "release", "list",
        "--repo", LIBRARY_REPO,
        "--exclude-drafts", "--exclude-pre-releases",
        "--limit", "1000",
        "--json", "tagName,publishedAt",
    )
    releases = []
    for r in json.loads(out):
        m = TAG_RE.match(r["tagName"])
        if m and r["publishedAt"]:
            releases.append((r["tagName"], tuple(map(int, m.groups())), parse_time(r["publishedAt"])))
    return sorted(releases, key=lambda r: r[2])


def eligible_releases() -> list[tuple[str, datetime]]:
    """Releases to tag as (tag, published_at), oldest first."""
    newest = (0, 0, 0)
    eligible = []
    for tag, version, published_at in library_releases():
        if version <= newest:
            continue  # maintenance release of an older line
        newest = version
        if version >= MIN_VERSION:
            eligible.append((tag, published_at))
    return eligible


def load_overrides(eligible_tags: set[str]) -> dict[str, str]:
    """Overrides as {tag: full commit SHA}, each checked to be a release and a commit on main."""
    if not OVERRIDES_FILE.exists():
        return {}
    overrides = {}
    for tag, ref in json.loads(OVERRIDES_FILE.read_text()).items():
        if tag not in eligible_tags:
            raise SystemExit(f"error: {OVERRIDES_FILE.name}: {tag} is not a tagged datajoint-python release")
        try:
            commit = run("git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
            run("git", "merge-base", "--is-ancestor", commit, "origin/main")
        except subprocess.CalledProcessError:
            raise SystemExit(f"error: {OVERRIDES_FILE.name}: {tag} -> {ref} is not a commit on main") from None
        overrides[tag] = commit
    return overrides


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print the tags without creating them")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    existing = {
        name: commit
        for name, commit in (
            line.split() for line in run("git", "tag", "--list", "--format=%(refname:short) %(objectname)").splitlines()
        )
    }
    eligible = eligible_releases()
    overrides = load_overrides({tag for tag, _ in eligible})

    to_push = []
    for i, (tag, published_at) in enumerate(eligible):
        if tag in overrides:
            commit = overrides[tag]
            if existing.get(tag) == commit:
                continue
            note = "override" if tag not in existing else f"override, moved from {existing[tag][:8]}"
        else:
            if tag in existing:
                continue
            cutoff = published_at + timedelta(days=GRACE_DAYS)
            if i + 1 < len(eligible):
                cutoff = min(cutoff, eligible[i + 1][1])
            if cutoff > now:
                print(f"{tag}  waiting until {cutoff:%Y-%m-%d %H:%M} UTC  (library published {published_at:%Y-%m-%d %H:%M})")
                continue
            commit = run("git", "rev-list", "-1", "--first-parent", f"--before={cutoff.isoformat()}", "origin/main")
            if not commit:
                print(f"warning: no commit on main before {tag}'s cutoff ({cutoff.isoformat()})", file=sys.stderr)
                continue
            note = f"main as of {cutoff:%Y-%m-%d %H:%M} UTC"
        print(f"{tag}  {commit[:8]}  (library published {published_at:%Y-%m-%d %H:%M} UTC; {note})")
        if not args.dry_run:
            run("git", "tag", "--force", tag, commit)
            to_push.append(f"+refs/tags/{tag}" if tag in existing else f"refs/tags/{tag}")

    if to_push:
        run("git", "push", "origin", *to_push)
    elif not args.dry_run:
        print("no tags to create or move")
    return 0


if __name__ == "__main__":
    sys.exit(main())
