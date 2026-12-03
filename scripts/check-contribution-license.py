#!/usr/bin/env python3
"""Fail-closed contribution licence check using trusted GitHub API JSON."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

DECLARATION = (
    "I accept CONTRIBUTION-LICENSE v1 for my contribution to this pull request, "
    "including Fabian Schmieder's right to use, relicense, and sublicense it "
    "without copyleft."
)
PROJECT_BOTS = {
    "dependabot[bot]",
    "github-actions[bot]",
    "metaneutrons-release-please[bot]",
}
PROJECT_BOT_LOGINS = {item.casefold() for item in PROJECT_BOTS}
SIGNED_OFF = re.compile(
    r"Signed-off-by:\s*(?P<name>[^<\n]+?)\s*<(?P<email>[^<>\s]+)>\s*",
    re.IGNORECASE,
)
COAUTHORED = re.compile(
    r"Co-authored-by:\s*(?P<name>[^<\n]+?)\s*<(?P<email>[^<>\s]+)>\s*",
    re.IGNORECASE,
)
COMMENT_IDENTITY = re.compile(
    rf"{re.escape(DECLARATION)}\n+\s*"
    r"Contributor:\s*(?P<name>[^<\n]+?)\s*<(?P<email>[^<>\s]+)>\s*",
    re.IGNORECASE | re.DOTALL,
)


def normalise(value: str) -> str:
    return " ".join(value.split())


def login_of(user: dict[str, Any] | None) -> str | None:
    if not isinstance(user, dict):
        return None
    login = user.get("login")
    return login if isinstance(login, str) and login else None


def is_project_bot(user: dict[str, Any] | None) -> bool:
    login = login_of(user)
    return bool(login and login.casefold() in PROJECT_BOT_LOGINS)


def email_of(commit: dict[str, Any]) -> str | None:
    data = commit.get("commit")
    author = data.get("author") if isinstance(data, dict) else None
    email = author.get("email") if isinstance(author, dict) else None
    return email.casefold().strip() if isinstance(email, str) and email.strip() else None


def message_of(commit: dict[str, Any]) -> str | None:
    data = commit.get("commit")
    message = data.get("message") if isinstance(data, dict) else None
    return message if isinstance(message, str) else None


def commit_sha(commit: dict[str, Any]) -> str:
    sha = commit.get("sha")
    return sha[:8] if isinstance(sha, str) else "<missing-sha>"


def trailer_lines(message: str) -> list[str]:
    """Return recognized trailers from the final contiguous trailer block."""
    lines = message.rstrip().splitlines()
    trailers: list[str] = []
    while lines:
        line = lines[-1].strip()
        if not re.match(r"^(?:Signed-off-by|Co-authored-by):", line, re.IGNORECASE):
            break
        trailers.append(line)
        lines.pop()
    return list(reversed(trailers))


def trailer_matches(message: str, pattern: re.Pattern[str]) -> list[re.Match[str]]:
    return [
        match
        for line in trailer_lines(message)
        if (match := pattern.fullmatch(line)) is not None
    ]


def immutable_acceptances(
    comments: list[dict[str, Any]],
) -> tuple[set[str], set[tuple[str, str]]]:
    """Collect account-authenticated comments that have never been edited."""
    accepted_logins: set[str] = set()
    accepted_identities: set[tuple[str, str]] = set()
    for comment in comments:
        user = comment.get("user")
        login = login_of(user)
        body = comment.get("body")
        created_at = comment.get("created_at")
        updated_at = comment.get("updated_at")
        if (
            login is None
            or is_project_bot(user)
            or not isinstance(body, str)
            or not isinstance(created_at, str)
            or created_at != updated_at
        ):
            continue
        text = body.replace("\r\n", "\n").strip()
        if text == DECLARATION:
            accepted_logins.add(login.casefold())
            continue
        match = COMMENT_IDENTITY.fullmatch(text)
        if match:
            accepted_identities.add(
                (
                    normalise(match.group("name")).casefold(),
                    match.group("email").casefold().strip(),
                )
            )
    return accepted_logins, accepted_identities


def check(
    pr: dict[str, Any],
    commits: list[dict[str, Any]],
    comments: list[dict[str, Any]],
) -> list[str]:
    problems: list[str] = []
    opener = pr.get("user")
    if not isinstance(opener, dict):
        problems.append("The pull request has no identifiable opener.")
        opener = {}
    opener_login = login_of(opener)
    if opener_login is None:
        problems.append("The pull request opener has no identifiable GitHub account.")
    elif opener_login.casefold().endswith("[bot]") and not is_project_bot(opener):
        problems.append("The pull request opener is an unrecognised automation identity.")

    expected_count = pr.get("commits")
    if not isinstance(expected_count, int):
        problems.append("The pull request does not report a numeric commit count.")
    elif expected_count != len(commits):
        problems.append(
            f"GitHub reported {expected_count} commits but the API returned "
            f"{len(commits)}; the complete commit list is required."
        )

    head = pr.get("head")
    head_sha = head.get("sha") if isinstance(head, dict) else None
    if not isinstance(head_sha, str) or not head_sha:
        problems.append("The pull request has no API-verified head SHA.")
    elif not commits:
        problems.append("The pull request has no commit data to bind to its head.")
    else:
        last_sha = commits[-1].get("sha")
        if last_sha != head_sha:
            problems.append(
                "The complete commit list does not end at the API-verified pull "
                "request head."
            )

    accepted_logins, accepted_identities = immutable_acceptances(comments)
    for commit in commits:
        user = commit.get("author")
        if user is not None and not isinstance(user, dict):
            problems.append(f"Commit {commit_sha(commit)} has malformed author data.")
            user = None
        message = message_of(commit)
        email = email_of(commit)
        if message is None or email is None:
            problems.append(
                f"Commit {commit_sha(commit)} has no complete author message/email."
            )
            continue

        signed = {
            match.group("email").casefold().strip()
            for match in trailer_matches(message, SIGNED_OFF)
        }
        if not is_project_bot(user):
            login = login_of(user)
            if login is None:
                problems.append(
                    f"Commit {commit_sha(commit)} is not linked to an identifiable "
                    "GitHub author."
                )
            else:
                if login.casefold() not in accepted_logins:
                    problems.append(
                        f"Commit {commit_sha(commit)} author lacks an unedited, "
                        "account-authenticated contribution acceptance comment."
                    )
            if email not in signed:
                problems.append(
                    f"Commit {commit_sha(commit)} needs a matching "
                    "Signed-off-by trailer."
                )

        for match in trailer_matches(message, COAUTHORED):
            coauthor_email = match.group("email").casefold().strip()
            coauthor_name = normalise(match.group("name")).casefold()
            if coauthor_email not in signed:
                problems.append(
                    f"Commit {commit_sha(commit)} has a co-author without a "
                    "matching Signed-off-by trailer."
                )
            if (coauthor_name, coauthor_email) not in accepted_identities:
                problems.append(
                    f"Commit {commit_sha(commit)} co-author lacks an unedited, "
                    "account-authenticated identity acceptance comment."
                )

    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "Usage: check-contribution-license.py "
            "<pull-request.json> <commits.json> <comments.json>",
            file=sys.stderr,
        )
        return 2
    try:
        with Path(argv[1]).open(encoding="utf-8") as handle:
            pr = json.load(handle)
        with Path(argv[2]).open(encoding="utf-8") as handle:
            commits = json.load(handle)
        with Path(argv[3]).open(encoding="utf-8") as handle:
            comments = json.load(handle)
    except (OSError, json.JSONDecodeError) as error:
        print(f"::error::Cannot read trusted GitHub input: {error}")
        return 2
    if (
        not isinstance(pr, dict)
        or not isinstance(commits, list)
        or not isinstance(comments, list)
        or any(not isinstance(comment, dict) for comment in comments)
    ):
        print("::error::GitHub input has the wrong shape.")
        return 2

    problems = check(pr, commits, comments)
    if problems:
        for problem in problems:
            print("::error::" + problem.replace("\n", "%0A"))
        print("See CONTRIBUTION-LICENSE.md and CONTRIBUTING.md.")
        return 1
    print("Authenticated contribution acceptance comments and human sign-offs are present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
