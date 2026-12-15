"""Verify one GitHub Pages release against Git, independently of local edits."""
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

from build import PDF, git_bytes

WAIT_SECONDS = 600
ACCESS_ERRORS = (OSError, subprocess.SubprocessError)


def time_left(deadline):
    if deadline is None:
        return 20
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("Verification deadline reached")
    return min(20, seconds)


def remote_tip(root, timeout=20):
    output = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", "origin", "refs/heads/gh-pages"],
        cwd=root, text=True, timeout=timeout)
    return output.split()[0]


def pages_run(root, sha, timeout=20):
    runs = json.loads(subprocess.check_output(
        ["gh", "run", "list", "--branch", "gh-pages", "--commit", sha,
         "--json", "workflowName,headSha,status,conclusion,url"],
        cwd=root, text=True, timeout=timeout))
    for run in runs:
        if (run["headSha"] == sha and (run.get("workflowName") or "").lower() in
                ("pages-build-deployment", "pages build and deployment")):
            result = run["conclusion"] if run["status"] == "completed" else "pending"
            return result, run["url"]
    return "pending", ""


def fetch(path, timeout=20):
    endpoint = {"index.html": "", "home/index.html": "home/"}.get(path, quote(path))
    request = Request("https://rcarril.com/" + endpoint, headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200 or not response.url.startswith("https://"):
            raise OSError("Expected HTTPS and HTTP 200")
        return response.read()


def expected_files(root, sha):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Specify the full release SHA")

    def git(*args):
        return git_bytes(root, *args)

    changed = git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z",
                  "--diff-filter=d", sha).decode().split("\0")
    paths = {"index.html", "home/index.html", PDF}
    paths.update(p for p in changed if Path(p).suffix.lower() in (".pdf", ".txt"))
    return {path: git("show", sha + ":" + path) for path in sorted(paths)}


def mismatches(expected, deadline):
    stale = []
    for path, content in expected.items():
        try:
            if fetch(path, timeout=time_left(deadline)) == content:
                continue
        except (OSError, HTTPException):
            pass
        stale.append(path)
    return stale


def verify(root, sha):
    expected = expected_files(root, sha)
    deadline = time.monotonic() + WAIT_SECONDS if WAIT_SECONDS else None
    url = ""
    while True:
        try:
            status, link = pages_run(root, sha, timeout=time_left(deadline))
            url = link or url
        except ACCESS_ERRORS + (json.JSONDecodeError,):
            status = "unverified"
        release = f"{sha} {url}".strip()
        stale = mismatches(expected, deadline) if status in ("success", "unverified") else []
        try:
            if remote_tip(root, timeout=time_left(deadline)) != sha:
                raise ValueError(f"Release superseded on gh-pages. {release}")
        except ACCESS_ERRORS:
            if status == "success":
                status = "unverified"
        if status not in ("pending", "unverified", "success"):
            raise ValueError(f"Pages failed ({status}). {release}")

        if status == "success" and not stale:
            print(f"Pages verified. {release} — {', '.join(expected)}")
            return
        remaining = deadline - time.monotonic() if deadline else 0
        if remaining > 0 and not (status == "unverified" and not stale):
            time.sleep(min(15, remaining))
            if time.monotonic() < deadline:
                continue
        state = "unverified" if status == "unverified" else "pending"
        details = "files unchecked" if status == "pending" else "files match"
        if stale:
            details = "stale or unavailable: " + ", ".join(stale)
        raise ValueError(f"Pages {state}. {release} — {details}")
