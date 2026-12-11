"""Tests for scripts/move_live_tag.py: the arguments it accepts, and the gcloud calls it makes."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import move_live_tag  # noqa: E402

IMAGE = "europe-west1-docker.pkg.dev/my-project/my-repo/my-image"
DIGEST = "sha256:" + "a" * 64


def run_main(*args, results=()):
    """Run main() with the given arguments and canned gcloud results.

    Returns (exit, calls): exit is the return value, or the text of a sys.exit; calls is each gcloud
    command line, in order.
    """
    calls = []
    queue = list(results)

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return queue.pop(0)

    out = contextlib.redirect_stdout(io.StringIO())
    err = contextlib.redirect_stderr(io.StringIO())
    with mock.patch.object(sys, "argv", ["move_live_tag.py", *args]), \
            mock.patch.object(move_live_tag.subprocess, "run", fake_run), out, err:
        try:
            code = move_live_tag.main()
        except SystemExit as e:
            code = e.code
    return code, calls


def done(returncode=0, stderr=""):
    return CompletedProcess([], returncode, stdout="", stderr=stderr)


class Arguments(unittest.TestCase):
    def test_wrong_argument_count_prints_the_usage_and_runs_nothing(self):
        for args in ((), (IMAGE,), (IMAGE, DIGEST, "extra")):
            code, calls = run_main(*args)
            self.assertIn("move_live_tag.py", str(code))
            self.assertEqual(calls, [])

    def test_an_image_that_is_not_an_artifact_registry_path_is_refused(self):
        for image in ("gcr.io/p/r/i", "europe-west1-docker.pkg.dev/p/r", "docker.pkg.dev/p/r/i",
                      "gcr.io/my-project/my-repo/my-image",
                      "docker.pkg.dev/my-project/my-repo/my-image",
                      "europe-west1-docker.pkg.dev/my-project/my-repo",
                      "-docker.pkg.dev/my-project/my-repo/my-image",
                      "europe-west1-docker.pkg.dev/my-project//my-image",
                      "europe-west1-docker.pkg.dev/my-project/My_Repo/my-image",
                      "europe-west1-docker.pkg.dev/p/my-repo/my-image",
                      "europe-west1-docker.example.com/my-project/my-repo/my-image",
                      "europe-west1-docker-pkg-dev/my-project/my-repo/my-image",
                      "EUROPE-WEST1-docker.pkg.dev/my-project/my-repo/my-image",
                      "europe-west1-docker.pkg.dev/my-project/my-repo/my-image:latest"):
            code, calls = run_main(image, DIGEST)
            self.assertIn("not an Artifact Registry image path", str(code))
            self.assertEqual(calls, [])

    def test_a_digest_that_is_not_sha256_of_64_hex_digits_is_refused(self):
        for digest in ("latest", "sha256:" + "a" * 63, "sha256:" + "a" * 65, "sha256:" + "G" * 64,
                       "sha1:" + "a" * 40, DIGEST + "\n"):
            code, calls = run_main(IMAGE, digest)
            self.assertIn("not an image digest", str(code))
            self.assertEqual(calls, [])


class Moving(unittest.TestCase):
    def test_an_existing_tag_is_moved_with_tags_update_and_nothing_else_runs(self):
        code, calls = run_main(IMAGE, DIGEST, results=[done()])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:5], ["gcloud", "artifacts", "tags", "update", "live"])

    def test_the_call_names_the_location_project_repository_package_and_digest(self):
        _, calls = run_main(IMAGE, DIGEST, results=[done()])
        self.assertEqual(sorted(calls[0][5:]), sorted([
            "--location=europe-west1", "--project=my-project", "--repository=my-repo",
            "--package=my-image", f"--version={DIGEST}", "--quiet"]))

    def test_a_package_path_with_slashes_is_kept_whole(self):
        _, calls = run_main(IMAGE + "/sub/pkg", DIGEST, results=[done()])
        self.assertIn("--package=my-image/sub/pkg", calls[0])

    def test_a_missing_tag_is_created_with_tags_create(self):
        for stderr in ("ERROR: NOT_FOUND: tag", "Tag Not Found"):
            code, calls = run_main(IMAGE, DIGEST, results=[done(1, stderr), done()])
            self.assertEqual(code, 0)
            self.assertEqual([c[3] for c in calls], ["update", "create"])
            self.assertEqual(calls[1][:5], ["gcloud", "artifacts", "tags", "create", "live"])
            self.assertEqual(calls[1][5:], calls[0][5:])

    def test_another_update_failure_stops_before_any_create(self):
        code, calls = run_main(IMAGE, DIGEST, results=[done(1, "PERMISSION_DENIED")])
        self.assertEqual(code, "could not move the live tag")
        self.assertEqual(len(calls), 1)

    def test_a_failed_create_fails_the_run(self):
        code, calls = run_main(IMAGE, DIGEST, results=[done(1, "NOT_FOUND"), done(1)])
        self.assertEqual(code, "could not create the live tag")
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
