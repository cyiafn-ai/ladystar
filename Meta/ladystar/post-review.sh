#!/usr/bin/env bash
# Records an agent's review of a pull request: posts the review as a comment and sets the "Ladystar review" commit
# status, which branch protection requires before a merge.
#
#   Meta/ladystar/post-review.sh <pr-number> <reviewed-commit-sha> <approve|request-changes> <review-file>
#
# The status is attached to the exact commit that was reviewed. If the pull request has moved on since, this refuses,
# because approving a commit you have not read is not a review. Any new push needs a new review.
set -euo pipefail

if [ $# -ne 4 ]; then
  echo "usage: $0 <pr-number> <reviewed-commit-sha> <approve|request-changes> <review-file>" >&2
  exit 2
fi

pr=$1
reviewed_sha=$2
verdict=$3
review_file=$4

case "$verdict" in
  approve)
    state=success
    description="Approved by agent review"
    ;;
  request-changes)
    state=failure
    description="Changes requested by agent review"
    ;;
  *)
    echo "verdict must be approve or request-changes" >&2
    exit 2
    ;;
esac

repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
head_sha=$(gh pr view "$pr" --repo "$repo" --json headRefOid --jq .headRefOid)
if [ "$(git rev-parse "$reviewed_sha")" != "$head_sha" ]; then
  echo "Pull request #$pr is now at $head_sha, not $reviewed_sha. Review the new head instead." >&2
  exit 1
fi

body=$(mktemp)
trap 'rm -f "$body"' EXIT
{
  echo "<!-- ladystar-review -->"
  echo "## Agent review of ${head_sha:0:12}: ${verdict}"
  echo
  cat "$review_file"
} > "$body"

gh pr comment "$pr" --repo "$repo" --body-file "$body"
gh api "repos/$repo/statuses/$head_sha" \
  -f state="$state" -f context="Ladystar review" -f description="$description" > /dev/null
echo "Posted ${verdict} for #$pr at ${head_sha}."
