"""Publish one previously built and reviewed candidate. Never compile during release."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from build import (CV_DIR, ROOT, current_record, digest, git, git_bytes, pdf_text, private_path,
                   read, replace, require)
import verification


def names(root, *args):
    return set(filter(None, git(root, *args, "-z").split("\0")))


def check_pdf(path):
    pdf_text(path)
    scan = subprocess.run(["texlua", str(ROOT / "pdf_metadata.lua"), str(path)],
                          capture_output=True)
    require(scan.returncode == 0, "Unsafe or unreadable PDF metadata: " + path.name)


def check_tree(root, tree, manifest):
    paths = names(root, "ls-tree", "-r", "--name-only", tree)
    for name, checksum in manifest.items():
        require(name in paths, "Missing public file in Git: " + name)
        data = git_bytes(root, "show", tree + ":" + name)
        require(digest(data) == checksum, "Unexpected bytes in release: " + name)


def commit_reviewed(root, cv, review, paths):
    base = review["base"]
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))

        def staged(*args):
            return subprocess.check_output(["git", *args], cwd=root, env=env, text=True).strip()

        staged("read-tree", base)
        staged("add", "--", *paths)
        tree = staged("write-tree")
        require(names(root, "diff", "--no-renames", "--name-only", base, tree) == set(paths),
                "Unexpected paths in release")
        check_tree(root, tree, review["public"])
        require(verification.remote_tip(root) == base, "Remote moved before commit")
        require(review == current_record(root, cv), "Inputs changed before commit")
        require(not git(root, "diff", "--cached", "--name-only"), "Existing staged work")
        # A path list here would reread working files instead of the isolated index.
        staged("commit", "-m", "Update academic profile and downloads")
        sha = git(root, "rev-parse", "HEAD")
        require(git(root, "rev-parse", sha + "^{tree}") == tree, "Commit changed after review")

    # Advance only our entries in the real index, leaving any concurrent edits alone.
    require(not git(root, "diff", "--cached", "--name-only", base, "--", *paths),
            "Index changed during commit. Reconcile before publishing " + sha)
    git(root, "restore", "--staged", "--source", sha, "--", *paths)
    return sha


def prepare(root, cv, token):
    payload = read(private_path(root, "cv-review.json"))
    require(digest(payload) == token, "Use the REVIEW value from the reviewed build")
    review = json.loads(payload)
    base = review["base"]
    require(review == current_record(root, cv), "Files or HEAD changed. Rebuild and review.")
    require(not git(root, "diff", "--cached", "--name-only"), "Existing staged work")
    changes = names(root, "diff", "--name-only", "--no-renames", "HEAD")
    changes |= names(root, "ls-files", "--others", "--exclude-standard")
    allowed = {p for p in review["public"] if p in ("index.html", "papers.json")
               or Path(p).suffix in (".pdf", ".txt")}
    require(changes <= allowed, "Unrelated edits or unlinked files: " + ", ".join(sorted(changes - allowed)))
    missing = set(review["public"]) - names(root, "ls-files") - changes
    require(not missing, "Ignored public files: " + ", ".join(sorted(missing)))
    require(verification.remote_tip(root) == base, "Reconcile local and remote history first")
    if not changes:
        check_tree(root, base, review["public"])
        return base, None

    paths = sorted(changes)
    for name in paths:
        if name.endswith(".pdf"):
            check_pdf(root / name)
    sha = commit_reviewed(root, cv, review, paths)
    release = {"sha": sha, "base": base, "files": review["public"]}
    replace(private_path(root, "cv-release.json"), json.dumps(release).encode())
    return sha, release


def push(root, sha):
    subprocess.run(["git", "push", "origin", sha + ":refs/heads/gh-pages"],
                   cwd=root, check=True, timeout=120)


def deliver(root, release):
    sha, base = release["sha"], release["base"]
    require(git(root, "show", "-s", "--format=%P", sha) == base, "Unexpected commit parent")
    check_tree(root, sha, release["files"])
    tip = verification.remote_tip(root)
    if tip == sha:
        return
    require(tip == base, "Remote diverged or superseded this release")
    print("Release commit", sha, flush=True)
    try:
        push(root, sha)
    except (OSError, subprocess.SubprocessError) as error:
        # A dropped connection does not tell us whether the server accepted the push.
        try:
            tip = verification.remote_tip(root)
        except (OSError, subprocess.SubprocessError):
            raise ValueError(f"Push status unknown. Check before retrying {sha}") from error
        require(tip in (base, sha), "Remote moved. Reconcile before publishing.")
        require(tip == sha, f"Push failed. Retry only with RETRY={sha}")


def publish(root, cv, review, retry):
    require(bool(review) != bool(retry), "Provide REVIEW or RETRY, exclusively")
    require(git(root, "symbolic-ref", "--short", "HEAD") == "gh-pages", "Expected gh-pages")
    require(git(root, "remote", "get-url", "--push", "--all", "origin") ==
            git(root, "remote", "get-url", "origin"), "Check origin push URL")
    if retry:
        release = json.loads(read(private_path(root, "cv-release.json")))
        require(re.fullmatch("[0-9a-f]{40}", retry) and retry == release["sha"],
                "Retry must identify the last reviewed release")
        sha = retry
    else:
        sha, release = prepare(root, cv, review)
    if release:
        deliver(root, release)
    verification.verify(root, sha)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["verify"]:
            verification.verify(ROOT, os.getenv("SHA", ""))
        else:
            publish(ROOT, CV_DIR, os.getenv("REVIEW", ""), os.getenv("RETRY", ""))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
