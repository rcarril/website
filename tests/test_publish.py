import os
import shutil
import subprocess
from unittest.mock import patch

from test_build import Workspace
import build
import publish
import verification


class PublishTests(Workspace):
    def setUp(self):
        super().setUp()
        self.remote = self.root.parent / "remote.git"
        self.git("init", "--bare", "-q", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.build()
        (self.root / "home").mkdir()
        (self.root / "home/index.html").write_text("redirect")
        self.git("add", "index.html", "carrilCV.pdf", "home/index.html")
        self.git("commit", "-qm", "Starting point")
        self.git("push", "-q", "origin", "gh-pages")
        self.base = self.git("rev-parse", "HEAD")
        mock = patch("verification.verify")
        self.verify = mock.start()
        self.addCleanup(mock.stop)

    def publish(self, review="", retry=""):
        publish.publish(self.root, self.cv, review, retry)

    def test_refuse_changed_or_staged(self):
        token = self.build()
        self.page.write_text("changed after review")
        with self.assertRaises(ValueError):
            self.publish(token)
        self.git("restore", "index.html")
        self.master.write_text(self.master.read_text() + "% local change")
        with self.assertRaises(ValueError):
            self.publish(token)
        token = self.build()
        (self.root / "unrelated.txt").write_text("private")
        self.git("add", "unrelated.txt")
        with self.assertRaises(ValueError):
            self.publish(token)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "unrelated.txt")
        self.assertEqual(verification.remote_tip(self.root), self.base)
        self.verify.assert_not_called()

    def test_ignored_download_is_not_publishable(self):
        self.paper["link"] = "extra.txt"
        self.save_data()
        (self.root / ".git/info/exclude").write_text("extra.txt\n")
        (self.root / "extra.txt").write_text("Citation")
        token = self.build()
        with self.assertRaisesRegex(ValueError, "extra.txt"):
            self.publish(token)
        self.assertEqual(verification.remote_tip(self.root), self.base)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_staged_candidate_or_modified_bio(self):
        (self.root / "ref.txt").write_text("Updated reference")
        token = self.build()
        self.page.write_text("New bio\n" + self.page.read_text())
        with self.assertRaisesRegex(ValueError, "changed"):
            self.publish(token)
        self.git("restore", "index.html")
        self.git("add", "ref.txt")
        with self.assertRaisesRegex(ValueError, "staged"):
            self.publish(token)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "ref.txt")
        self.assertEqual(verification.remote_tip(self.root), self.base)

    def test_reject_unreviewed_commit_and_remote_race(self):
        self.git("commit", "--allow-empty", "-qm", "unrelated")
        with self.assertRaises(ValueError):
            self.publish(self.build())
        self.git("push", "-q", "origin", "gh-pages")
        token = self.build()
        self.git("--git-dir=" + str(self.remote), "update-ref", "refs/heads/gh-pages", self.base)
        with self.assertRaises(ValueError):
            self.publish(token)
        self.verify.assert_not_called()

    def test_last_remote_check_cannot_add_later_edits_to_history(self):
        ref = self.root / "ref.txt"
        ref.write_text("Reviewed citation")
        token = self.build()
        calls = []

        def change_during_check(root):
            calls.append(root)
            if len(calls) == 2:
                ref.write_text("Unreviewed edit")
            return self.base

        with patch("verification.remote_tip", side_effect=change_during_check), self.assertRaises(ValueError):
            self.publish(token)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(ref.read_text(), "Unreviewed edit")
        self.assertEqual(verification.remote_tip(self.root), self.base)

    def test_commit_failure_leaves_index_clean(self):
        (self.root / "ref.txt").write_text("New citation")
        hook = self.root / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        token = self.build()
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            self.publish(token)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        hook.unlink()
        self.publish(token)
        self.assertEqual(verification.remote_tip(self.root), self.git("rev-parse", "HEAD"))

    def test_silently_excluded_tracked_download(self):
        self.git("update-index", "--assume-unchanged", "ref.txt")
        (self.root / "ref.txt").write_text("New citation")
        token = self.build()
        with self.assertRaisesRegex(ValueError, "ref.txt"):
            self.publish(token)
        self.verify.assert_not_called()

    def test_remote_moves_before_commit(self):
        (self.root / "ref.txt").write_text("New citation")
        token = self.build()
        with patch("verification.remote_tip", side_effect=[self.base, "f" * 40]):
            with self.assertRaises(ValueError):
                self.publish(token)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_retry_uses_commit_after_failed_push(self):
        self.paper["title"] = "New title"
        self.save_data()
        token = self.build()
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        with self.assertRaises(ValueError):
            self.publish(token)
        sha = self.git("rev-parse", "HEAD")
        self.assertNotEqual(sha, self.base)
        self.assertEqual(verification.remote_tip(self.root), self.base)
        hook.unlink()
        self.master.write_text("unpublished")
        self.local.write_bytes(b"new local CV")
        with self.assertRaises(ValueError):
            self.publish(retry=self.base)
        self.publish(retry=sha)
        self.assertEqual(verification.remote_tip(self.root), sha)
        self.verify.assert_called_once_with(self.root, sha)
        self.assertEqual(self.local.read_bytes(), b"new local CV")
        self.git("commit", "--allow-empty", "-qm", "Other release")
        self.git("push", "-q", "origin", "gh-pages")
        with self.assertRaises(ValueError):
            self.publish(retry=sha)

    def test_lost_ack_and_repeat(self):
        (self.root / "ref.txt").write_text("updated citation")
        token = self.build()
        real_push = publish.push

        def lost(root, sha):
            real_push(root, sha)
            raise subprocess.CalledProcessError(1, "push")

        with patch("publish.push", side_effect=lost):
            self.publish(token)
        sha = self.git("rev-parse", "HEAD")
        self.assertEqual(verification.remote_tip(self.root), sha)
        self.assertEqual(self.git("diff", "--name-only", self.base, sha), "ref.txt")
        self.publish(retry=sha)
        self.publish(self.build())
        self.assertEqual(self.git("rev-parse", "HEAD"), sha)
        self.assertEqual(self.verify.call_count, 3)

    def test_rehearse_make_with_replaced_download(self):
        # The isolated copy only contacts its disposable remote. Fake the Pages responses.
        for name in ("Makefile", "build.py", "verification.py", "publish.py", "pdf_metadata.lua"):
            shutil.copyfile(build.ROOT / name, self.root / name)
        with (self.root / "verification.py").open("a") as script:
            script.write('\ndef pages_run(root, sha, **kw): return "success", "https://example.test/run"\n'
                         'def fetch(path, **kw): return subprocess.check_output('
                         '["git", "show", remote_tip(Path.cwd()) + ":" + path])\n')
        self.git("add", "Makefile", "build.py", "verification.py", "publish.py", "pdf_metadata.lua")
        self.paper["link"] = "paper.pdf"
        self.save_data()
        download = self.root / "paper.pdf"
        download.write_bytes(self.pdf.read_bytes())
        self.build()
        self.git("add", "paper.pdf", "papers.json", "index.html")
        self.git("commit", "-qm", "Start rehearsal")
        self.git("push", "-q", "origin", "gh-pages")
        before = self.git("rev-parse", "HEAD")
        revised = build.compile_cv(build.inputs(self.root, self.cv), b"Revised draft\n", [])
        download.write_bytes(revised)
        token = self.build()
        clean_env = dict(os.environ, CV_DIR=str(self.cv), GIT_ALLOW_PROTOCOL="file")
        output = subprocess.check_output(["make", "publish", "REVIEW=" + token],
                                         cwd=self.root, env=clean_env, text=True)
        self.assertIn("Pages verified", output)
        self.assertIn("paper.pdf", output)
        self.assertEqual(self.git("diff", "--name-only", before, "HEAD"), "paper.pdf")
        self.assertEqual(self.git("rev-parse", "HEAD"), verification.remote_tip(self.root))
