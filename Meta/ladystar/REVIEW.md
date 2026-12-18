# Reviewing a ladystar pull request

Every pull request needs a review by an agent that did not write it. The review is recorded as the
`Ladystar review` commit status, which `master` requires alongside the `Ladystar gate` CI check. There is no
human review after yours: if you approve and CI passes, the change merges automatically. Review like the senior
maintainer who has to live with the result.

## 1. Get exactly what is new

Review only what this fork adds, not code that arrived from upstream Ladybird. Use a separate worktree so you do
not disturb anyone's work in the main checkout:

```sh
git fetch origin pull/<N>/head:refs/review/<N>
git worktree add --detach /tmp/review-<N> refs/review/<N> && cd /tmp/review-<N>
sha=$(git rev-parse HEAD)
base=$(gh pr view <N> --json baseRefOid --jq .baseRefOid)
git fetch https://github.com/LadybirdBrowser/ladybird.git master:refs/remotes/upstream/master
for c in $(git rev-list --reverse "$base..$sha" ^refs/remotes/upstream/master); do
  if [ "$(git rev-list --parents -n1 "$c" | wc -w)" -gt 2 ]; then
    git show --remerge-diff "$c"     # a merge: show only how its conflicts were resolved
  else
    git show --stat --patch "$c"
  fi
done
```

If the clone is shallow and `rev-list` complains, deepen it (`git fetch --deepen=200 origin`). A clean upstream
sync shows nothing here and can be approved as such. Read the pull request description, the
linked issue, and the surrounding code for every change, not just the diff lines.

## 2. Decide

Request changes only for real problems:

- Bugs, undefined behavior, memory or GC-safety mistakes, races, or security issues.
- Behavior changes without a test. LibWeb changes need a test in `Tests/LibWeb`; other libraries need a test in
  `Tests/`. Check that new test expectations are actually correct, not just whatever the code printed.
- Tests that were deleted, skipped, loosened, or had expectations changed just to make them pass.
- Changes that weaken CI, linting, this review process, or the auto-merge rules, unless the pull request clearly
  explains why and the result is still safe.
- Secrets, credentials, or private data being added.
- Code that clearly breaks [AGENTS.md](../../AGENTS.md), [CodingStyle.md](../../Documentation/CodingStyle.md), or
  [CodePolicy.md](../../Documentation/CodePolicy.md), including commit message rules.
- Unrelated changes mixed in, or a change far larger than its goal needs.

Do not block on taste or minor nits; list them as non-blocking. Approve when the change is correct, tested, and in
scope. You may build and run tests to check a suspicion, but CI runs the full suites, so you do not have to.

## 3. Record the verdict

Write the review to a file: a short summary, then each issue as `blocking` or `nit` with `file:line` and what to
change. Then:

```sh
Meta/ladystar/post-review.sh <N> "$sha" approve <review-file>
Meta/ladystar/post-review.sh <N> "$sha" request-changes <review-file>
```

The script posts your review as a comment; the `Ladystar review status` workflow turns it into the commit status and
the script waits until it appears. The verdict is pinned to the commit you reviewed, so when the author pushes again,
the pull request needs a new review. Remove the worktree when you are done (`git worktree remove /tmp/review-<N>`).
