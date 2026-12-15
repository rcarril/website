import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verification as v


class VerificationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.files = {"index.html": b"homepage", "home/index.html": b"redirect",
                      "carrilCV.pdf": b"reviewed CV", "draft.pdf": b"old",
                      "unused.pdf": b"unchanged"}
        self.git("init", "-q")
        for path, content in self.files.items():
            dest = self.root / path
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(content)
        self.commit()
        self.files["draft.pdf"] = b"new"
        (self.root / "draft.pdf").write_bytes(b"new")
        self.commit()
        self.sha = self.git("rev-parse", "HEAD")
        (self.root / "carrilCV.pdf").write_bytes(b"unpublished CV")
        self.run_url = "https://example.test/123"
        self.live = self.files.copy()
        self.fetch = self.stub("fetch", side_effect=lambda path, **kw: self.live[path])
        self.tip = self.stub("remote_tip", return_value=self.sha)
        self.pages = self.stub("pages_run", return_value=("success", self.run_url))
        self.sleep = self.stub("time.sleep", side_effect=AssertionError("unexpected sleep"))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.test",
                 "commit", "-q", "--no-gpg-sign", "-m", "Fixture")

    def stub(self, name, **kwargs):
        p = patch("verification." + name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def test_exact_commit_and_replaced_download(self):
        self.live["draft.pdf"] = b"old"
        self.sleep.side_effect = lambda _: self.live.update(self.files)
        v.verify(self.root, self.sha)
        self.sleep.assert_called_once()
        self.assertEqual({c.args[0] for c in self.fetch.call_args_list},
                         set(self.files) - {"unused.pdf"})

    def test_successful_run_stale_cv(self):
        self.live["carrilCV.pdf"] = b"unpublished CV"
        with patch.object(v, "WAIT_SECONDS", 0):
            with self.assertRaises(ValueError) as error:
                v.verify(self.root, self.sha)
        for part in ("pending", self.run_url, self.sha, "carrilCV.pdf"):
            self.assertIn(part, str(error.exception))

    def test_no_status_access_checks_files(self):
        self.pages.side_effect = OSError()
        with self.assertRaisesRegex(ValueError, "unverified.*files match"):
            v.verify(self.root, self.sha)
        self.assertIn("draft.pdf", {c.args[0] for c in self.fetch.call_args_list})

    def test_remote_changes_during_download(self):
        def download(path, **kw):
            self.tip.return_value = "b" * 40
            return self.live[path]
        self.fetch.side_effect = download
        with self.assertRaisesRegex(ValueError, "superseded"):
            v.verify(self.root, self.sha)

    def test_file_check_unavailable(self):
        self.fetch.side_effect = TimeoutError()
        with patch.object(v, "WAIT_SECONDS", 0):
            with self.assertRaisesRegex(ValueError, "pending.*unavailable.*draft.pdf"):
                v.verify(self.root, self.sha)

    def test_failed_or_superseded(self):
        self.pages.return_value = ("failure", self.run_url)
        with self.assertRaisesRegex(ValueError, "failed.*123"):
            v.verify(self.root, self.sha)
        self.tip.return_value = "b" * 40
        with self.assertRaisesRegex(ValueError, "superseded"):
            v.verify(self.root, self.sha)

    def test_no_extra_poll_after_deadline(self):
        clock = [0]
        self.pages.return_value = ("pending", self.run_url)
        self.sleep.side_effect = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        with patch.object(v, "WAIT_SECONDS", 7), patch("verification.time.monotonic", lambda: clock[0]):
            with self.assertRaisesRegex(ValueError, "pending.*123"):
                v.verify(self.root, self.sha)
        self.pages.assert_called_once()

    def test_no_download_after_deadline(self):
        clock = [0]

        def slow(path, *args, **kwargs):
            clock[0] += 10
            return self.live[path]

        self.fetch.side_effect = slow
        with patch.object(v, "WAIT_SECONDS", 7), patch("verification.time.monotonic", lambda: clock[0]):
            with self.assertRaisesRegex(ValueError, "pending|unverified"):
                v.verify(self.root, self.sha)
        self.fetch.assert_called_once()

    def test_pending_run(self):
        self.pages.return_value = ("pending", self.run_url)
        with patch.object(v, "WAIT_SECONDS", 0):
            with self.assertRaisesRegex(ValueError, "pending.*123"):
                v.verify(self.root, self.sha)


class RunTests(unittest.TestCase):
    @patch("verification.subprocess.check_output")
    def test_only_matching_run(self, output):
        sha = "a" * 40
        run = dict(headSha=sha, workflowName="pages-build-deployment",
                   status="completed", conclusion="success", url="example")
        other = [dict(run, headSha="b" * 40), dict(run, workflowName="other"),
                 dict(run, workflowName=None)]
        output.return_value = json.dumps(other)
        self.assertEqual(v.pages_run(".", sha), ("pending", ""))
        output.return_value = json.dumps(other + [run])
        self.assertEqual(v.pages_run(".", sha), ("success", "example"))
