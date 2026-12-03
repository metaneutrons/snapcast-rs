#!/usr/bin/env python3
"""Unit tests for scripts/check-contribution-license.py."""
from __future__ import annotations

import runpy
import unittest
from pathlib import Path

CHECKER = runpy.run_path(
    str(Path(__file__).with_name("check-contribution-license.py"))
)
DECLARATION = CHECKER["DECLARATION"]
OWNER = "metaneutrons"


def user(login: str) -> dict[str, str]:
    return {"login": login, "type": "User"}


def commit(
    login: str,
    *,
    email: str | None = None,
    trailers: str = "",
    sha: str = "0123456789abcdef",
) -> dict:
    email = email or f"{login}@example.org"
    return {
        "sha": sha,
        "author": user(login),
        "commit": {
            "author": {"name": login, "email": email},
            "message": "fix: exercise checker\n\n" + trailers,
        },
    }


def acceptance(
    login: str,
    *,
    identity: str | None = None,
    edited: bool = False,
) -> dict[str, object]:
    body = DECLARATION
    if identity is not None:
        body += "\n\nContributor: " + identity
    return {
        "user": user(login),
        "body": body,
        "created_at": "2026-12-03T14:00:00Z",
        "updated_at": "2026-12-03T14:00:01Z" if edited else "2026-12-03T14:00:00Z",
    }


def pr(
    opener: str,
    commits: list[dict],
    *,
    body: str = "",
    count: int | None = None,
) -> dict:
    return {
        "user": user(opener),
        "commits": len(commits) if count is None else count,
        "body_html": "",
        "body": body,
        "head": {
            "repo": {"id": 2},
            "sha": commits[-1]["sha"] if commits else None,
        },
        "base": {"repo": {"id": 1}},
    }


class ContributionLicenceTests(unittest.TestCase):
    def test_external_author_needs_authenticated_acceptance_and_signoff(self) -> None:
        c = commit("alice", trailers="Signed-off-by: alice <alice@example.org>")
        self.assertEqual(
            CHECKER["check"](
                pr("alice", [c]), [c], [acceptance("alice")]
            ),
            [],
        )

    def test_edit_or_description_cannot_substitute_for_acceptance(self) -> None:
        c = commit("alice", trailers="Signed-off-by: alice <alice@example.org>")
        body = "- [x] " + DECLARATION
        problems = CHECKER["check"](pr("alice", [c], body=body), [c], [])
        self.assertTrue(any("account-authenticated" in problem for problem in problems))

        problems = CHECKER["check"](
            pr("alice", [c]), [c], [acceptance("alice", edited=True)]
        )
        self.assertTrue(any("account-authenticated" in problem for problem in problems))

    def test_every_human_commit_author_needs_a_matching_signoff(self) -> None:
        c = commit("alice")
        problems = CHECKER["check"](
            pr("alice", [c]), [c], [acceptance("alice")]
        )
        self.assertTrue(any("Signed-off-by" in problem for problem in problems))

    def test_mixed_trailer_block_checks_coauthor_and_signoff(self) -> None:
        c = commit(
            "alice",
            trailers=(
                "Co-authored-by: Bob <bob@example.org>\n"
                "Signed-off-by: alice <alice@example.org>"
            ),
        )
        comments = [
            acceptance("alice"),
            acceptance("bob-account", identity="Bob <bob@example.org>"),
        ]
        problems = CHECKER["check"](pr("alice", [c]), [c], comments)
        self.assertTrue(any("co-author without" in problem for problem in problems))

        c["commit"]["message"] += "\nSigned-off-by: Bob <bob@example.org>"
        self.assertEqual(CHECKER["check"](pr("alice", [c]), [c], comments), [])

    def test_coauthor_identity_is_not_exempt_by_name(self) -> None:
        c = commit(
            "alice",
            trailers=(
                "Co-authored-by: Alice Bot <bot@example.org>\n"
                "Signed-off-by: alice <alice@example.org>"
            ),
        )
        problems = CHECKER["check"](
            pr("alice", [c]), [c], [acceptance("alice")]
        )
        self.assertTrue(any("identity acceptance" in problem for problem in problems))

    def test_trailers_inside_code_are_not_signoffs(self) -> None:
        c = commit("alice")
        fence = chr(96) * 3
        c["commit"]["message"] = (
            "fix: exercise checker\n\n" + fence + "\n"
            "Signed-off-by: alice <alice@example.org>\n" + fence
        )
        problems = CHECKER["check"](
            pr("alice", [c]), [c], [acceptance("alice")]
        )
        self.assertTrue(any("Signed-off-by" in problem for problem in problems))

    def test_incomplete_commit_api_fails_closed(self) -> None:
        c = commit(
            "alice", trailers="Signed-off-by: alice <alice@example.org>"
        )
        problems = CHECKER["check"](
            pr("alice", [c], count=2), [c], [acceptance("alice")]
        )
        self.assertTrue(any("complete commit list" in problem for problem in problems))

    def test_project_bot_is_explicitly_exempt_but_humans_are_not(self) -> None:
        maintainer_commit = commit(
            OWNER, trailers="Signed-off-by: maintainer <metaneutrons@example.org>"
        )
        self.assertTrue(
            CHECKER["check"](pr(OWNER, [maintainer_commit]), [maintainer_commit], [])
        )

        bot = user("dependabot[bot]")
        bot_commit = commit("dependabot[bot]")
        bot_pr = {
            "user": bot,
            "commits": 1,
            "body_html": "",
            "body": "",
            "head": {"sha": bot_commit["sha"]},
        }
        self.assertEqual(CHECKER["check"](bot_pr, [bot_commit], []), [])

        unknown_bot = commit("other[bot]")
        unknown_pr = {
            "user": user("other[bot]"),
            "commits": 1,
            "body_html": "",
            "body": "",
            "head": {"sha": unknown_bot["sha"]},
        }
        self.assertTrue(CHECKER["check"](unknown_pr, [unknown_bot], []))

    def test_description_version_does_not_count_as_acceptance(self) -> None:
        c = commit("alice", trailers="Signed-off-by: alice <alice@example.org>")
        old = "- [x] I accept CONTRIBUTION-LICENSE v2 for my contribution."
        self.assertTrue(CHECKER["check"](pr("alice", [c], body=old), [c], []))


if __name__ == "__main__":
    unittest.main()
