#!/usr/bin/env bash
# Records an agent's review of a pull request. Posts the review as a comment with a machine-readable marker; the
# "Ladystar review status" workflow then turns it into the "Ladystar review" commit status that master requires.
#
#   Meta/ladystar/post-review.sh <pr-number> <reviewed-commit-sha> <approve|request-changes> <review-file>
#
# The verdict applies to the exact commit that was reviewed. If the pull request has moved on since, this refuses,
# because approving a commit you have not read is not a review. Any new push needs a new review.
set -euo pipefail

if [ $# -ne 4 ]; then
  echo "usage: $0 <pr-number> <reviewed-commit-sha> <approve|request-changes> <review-file>" >&2
  exit 2
fi

pr=$1
verdict=$3
review_file=$4

case "$verdict" in
  approve|request-changes) ;;
  *)
    echo "verdict must be approve or request-changes" >&2
    exit 2
    ;;
esac

# The reviewed commit must exist locally, i.e. it must be what you actually read.
if ! reviewed_sha=$(git rev-parse --verify --quiet "$2^{commit}"); then
  echo "Commit $2 is not in this checkout. Fetch and read it before reviewing it." >&2
  exit 1
fi

# Prefer GH_REPO, then origin. `gh repo view` can pick an `upstream` remote instead.
repo=${GH_REPO:-$(git remote get-url origin | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')}

head_sha=$(gh pr view "$pr" --repo "$repo" --json headRefOid --jq .headRefOid)
if [ "$reviewed_sha" != "$head_sha" ]; then
  echo "Pull request #$pr is now at $head_sha, not $reviewed_sha. Review the new head instead." >&2
  exit 1
fi

body=$(mktemp)
trap 'rm -f "$body"' EXIT
{
  echo "<!-- ladystar-review sha=${head_sha} verdict=${verdict} -->"
  echo "## Agent review of ${head_sha:0:12}: ${verdict}"
  echo
  cat "$review_file"
} > "$body"

gh pr comment "$pr" --repo "$repo" --body-file "$body"

# Wait for the workflow to record the status, so a failure there is not silently mistaken for a recorded review.
for _ in $(seq 1 36); do
  state=$(gh api "repos/$repo/commits/$head_sha/statuses" \
    --jq '[.[] | select(.context == "Ladystar review")][0].state // empty')
  if [ -n "$state" ]; then
    echo "Recorded \"Ladystar review\" = ${state} for #$pr at ${head_sha}."
    exit 0
  fi
  sleep 5
done

echo "The review comment was posted, but no \"Ladystar review\" status appeared on ${head_sha} within 3 minutes." >&2
echo "Check the \"Ladystar review status\" workflow run for this comment." >&2
exit 1
