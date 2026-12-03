# Contributing to snapcast-rs

## Development

Use the repository's Rust toolchain and run the relevant checks before opening a
pull request:

```bash
cargo fmt --all -- --check
cargo test --workspace
cargo clippy --all-targets -- -D warnings
```

Keep a pull request focused. Describe the behaviour changed, compatibility
impact and verification performed. Conventional Commit titles and commit
subjects are checked by CI.

## Contribution licence

The project remains GPL-3.0-only. A separate prospective contribution licence
gives Fabian Schmieder (GitHub `metaneutrons`) a direct, non-exclusive right
to use, modify, combine, distribute and sublicense an accepted contribution,
including in proprietary products. It does not transfer copyright, change the
public GPL licence, or clear earlier or third-party code.

Read the full [English Contribution Licence](CONTRIBUTION-LICENSE.md) and the
[German version](CONTRIBUTION-LICENSE.de.md) before submitting code.

For every human commit author:

1. After the published licence version is in the repository, post the exact
   acceptance text below as an unedited top-level comment from your own
   authenticated GitHub account. For a `Co-authored-by` trailer, add a second
   paragraph `Contributor: Full Name <email>`.

   `I accept CONTRIBUTION-LICENSE v1 for my contribution to this pull request, including Fabian Schmieder's right to use, relicense, and sublicense it without copyleft.`

2. Sign every commit containing your material with `git commit -s`.
3. If a commit has a `Co-authored-by` trailer, each named co-author must add
   a matching `Signed-off-by` trailer and their own identity acceptance
   comment. A maintainer must manually confirm the authenticated account is
   the named rights holder because GitHub does not map trailer emails to
   accounts.
4. Identify code, documentation, data, artwork, generated or AI-assisted
   material from third parties, with its source and licence. Do not submit
   confidential or employer-owned material without permission.

GitHub account authentication proves control of an account, not copyright
ownership. The Contributor's licence assurances and any required manual rights
review remain necessary.

The checkbox in the pull-request template is only an administrative reminder;
it is editable and is not acceptance. The automated check runs from the
trusted base branch, never from the pull-request head. It retrieves the
complete pull request, commit list and top-level comments through the GitHub
API; verifies each human commit author's account, each unedited acceptance
comment (`created_at == updated_at`), and each sign-off; and fails closed if
data is incomplete or an author cannot be identified. Project bot commits are
exempt only for the exact allowlist in the checker.

The workflow also publishes the `contribution-licence/head` commit status to
the API-verified pull-request head SHA. This is separate from the default
`pull_request_target` check context, which is base-bound. Before making that
status required in repository rules, the owner must dry-run it on both a
same-repository branch and a fork PR and verify that the status is attached
to the exact head commit. No repository rules or required-status setting is
changed by this branch. If a fork cannot receive the status, do not merge on
the basis of a base-bound check; use a separately reviewed owner gate or a
trusted status bridge.

Commit statuses are scoped to a commit rather than to a legal acceptance record.
If the same head SHA is used by more than one pull request, or concurrent
comment-driven runs overlap, a maintainer must manually inspect the current
pull-request comments and head immediately before merge. The status alone is
not sufficient evidence in that situation.

This licence is prospective. If you want to contribute material that was
submitted before version 1, ask for a separate written rights review before
reuse or proprietary distribution.

