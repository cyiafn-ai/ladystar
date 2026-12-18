#!/usr/bin/env python3
"""
AI code review gate for ladystar pull requests.

Reviews only what is new to this fork: commits that did not come from upstream Ladybird, plus the conflict
resolutions of upstream merges (via `git show --remerge-diff`). A clean upstream sync therefore has nothing to
review and passes immediately.

Talks to any OpenAI-compatible chat completions endpoint. Defaults to Gemini's.

Environment:
  REVIEW_API_KEY    (required) API key for the endpoint. Repository secret LADYSTAR_REVIEW_API_KEY.
  REVIEW_API_BASE   (optional) Base URL. Repository variable LADYSTAR_REVIEW_API_BASE.
  REVIEW_MODEL      (optional) Model name. Repository variable LADYSTAR_REVIEW_MODEL.
  GITHUB_TOKEN, REPOSITORY, PR_NUMBER, PR_TITLE, PR_BODY, BASE_SHA, HEAD_SHA (set by the workflow).

Exits non-zero (blocking the merge) if the reviewer requests changes, or if the review could not be done at all.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from typing import Optional

DEFAULT_API_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-2.5-pro"
UPSTREAM_URL = "https://github.com/LadybirdBrowser/ladybird.git"
MAX_DIFF_CHARS = 600_000
COMMENT_MARKER = "<!-- ladystar-ai-review -->"

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

SYSTEM_PROMPT = """\
You are the final reviewer for ladystar, a fork of the Ladybird web browser (C++ and Rust). There is no human
review: if you approve and CI passes, the change is merged automatically. Be the careful senior maintainer.

Request changes only for real problems, such as:
- Bugs, undefined behavior, memory or GC-safety mistakes, races, or security issues.
- Behavior changes without a test. LibWeb changes need a test in Tests/LibWeb; other libraries need a test in Tests/.
- Tests that were deleted, skipped, loosened, or had their expectations changed just to make them pass.
- Changes that weaken CI, linting, the review gate, or the auto-merge rules, unless the pull request clearly
  explains why and the change is still safe.
- Secrets, credentials, or private data being added.
- Code that clearly breaks the project's coding style or the rules in AGENTS.md.
- Unrelated changes mixed into the pull request, or changes far larger than the stated goal needs.

Do not block on matters of taste or minor nits; mention them as non-blocking. Approve when the change is correct,
tested, and in scope.

Reply with only a JSON object, no other text:
{
  "verdict": "approve" | "request_changes",
  "summary": "one short paragraph",
  "issues": [
    {"severity": "blocking" | "nit", "file": "path or empty", "line": 0, "comment": "what is wrong and how to fix"}
  ]
}
"""


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True, errors="replace"
    ).stdout


def collect_fork_changes(base: str, head: str) -> str:
    git("fetch", "--quiet", "--no-tags", UPSTREAM_URL, "master:refs/remotes/upstream/master")
    shas = git("rev-list", "--reverse", f"{base}..{head}", "^refs/remotes/upstream/master").split()

    parts = []
    for sha in shas:
        parents = git("rev-list", "--parents", "-n1", sha).split()[1:]
        if len(parents) > 1:
            # For merges, show only what was changed while resolving the merge, relative to an automatic re-merge.
            resolution = git("show", "--remerge-diff", "--format=", sha)
            if resolution.strip():
                header = git("log", "-1", "--format=Merge commit %H%n%n%B", sha)
                parts.append(f"{header}\nConflict resolution (remerge diff):\n{resolution}")
        else:
            parts.append(git("show", "--stat", "--patch", "--format=Commit %H%nAuthor: %an%n%n%B", sha))
    return "\n\n".join(parts)


def read_guidelines() -> str:
    agents = REPO_ROOT / "AGENTS.md"
    return agents.read_text(errors="replace") if agents.exists() else ""


def call_model(messages: list[dict]) -> str:
    api_base = (os.environ.get("REVIEW_API_BASE") or DEFAULT_API_BASE).rstrip("/")
    model = os.environ.get("REVIEW_MODEL") or DEFAULT_MODEL
    payload = json.dumps({"model": model, "messages": messages, "temperature": 0.1}).encode()

    last_error = None
    for attempt in range(4):
        request = urllib.request.Request(
            f"{api_base}/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {os.environ['REVIEW_API_KEY']}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                return json.load(response)["choices"][0]["message"]["content"]
        except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as error:
            last_error = error
            detail = error.read().decode(errors="replace")[:500] if isinstance(error, urllib.error.HTTPError) else ""
            print(f"Review request failed (attempt {attempt + 1}): {error} {detail}", file=sys.stderr)
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"Review endpoint kept failing: {last_error}")


def parse_verdict(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"Reviewer did not return JSON:\n{text[:2000]}")
    result = json.loads(match.group(0))
    if result.get("verdict") not in ("approve", "request_changes"):
        raise ValueError(f"Reviewer returned an unknown verdict: {result.get('verdict')!r}")
    return result


def format_comment(result: dict) -> str:
    icon = "✅ Approved" if result["verdict"] == "approve" else "❌ Changes requested"
    lines = [COMMENT_MARKER, f"## AI review: {icon}", "", result.get("summary", "").strip()]
    issues = result.get("issues") or []
    if issues:
        lines += ["", "| Severity | Location | Comment |", "| --- | --- | --- |"]
        for issue in issues:
            location = issue.get("file") or ""
            if location and issue.get("line"):
                location += f":{issue['line']}"
            comment = str(issue.get("comment", "")).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {issue.get('severity', '')} | `{location}` | {comment} |")
    lines += ["", f"<sub>Reviewed commit {os.environ['HEAD_SHA']}.</sub>"]
    return "\n".join(lines)


def github(method: str, path: str, body: Optional[dict] = None):
    request = urllib.request.Request(
        f"https://api.github.com{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def post_comment(text: str) -> None:
    repo, number = os.environ["REPOSITORY"], os.environ["PR_NUMBER"]
    try:
        comments = github("GET", f"/repos/{repo}/issues/{number}/comments?per_page=100")
        existing = next((c for c in comments if COMMENT_MARKER in (c.get("body") or "")), None)
        if existing:
            github("PATCH", f"/repos/{repo}/issues/comments/{existing['id']}", {"body": text})
        else:
            github("POST", f"/repos/{repo}/issues/{number}/comments", {"body": text})
    except urllib.error.URLError as error:
        # Never let a failed comment change the verdict; the job log has the full review too.
        print(f"Could not post the review comment: {error}", file=sys.stderr)


def main() -> int:
    if not os.environ.get("REVIEW_API_KEY"):
        print("::error::The LADYSTAR_REVIEW_API_KEY secret is not set, so this pull request cannot be reviewed.")
        return 1

    diff = collect_fork_changes(os.environ["BASE_SHA"], os.environ["HEAD_SHA"])
    if not diff.strip():
        print("Nothing new to this fork (clean upstream sync). Approving.")
        return 0

    truncated = len(diff) > MAX_DIFF_CHARS
    if truncated:
        diff = diff[:MAX_DIFF_CHARS]

    user_prompt = "\n\n".join(
        [
            "# Repository rules (AGENTS.md)",
            read_guidelines() or "(none)",
            "# Pull request",
            f"Title: {os.environ.get('PR_TITLE', '')}",
            f"Description:\n{os.environ.get('PR_BODY', '') or '(empty)'}",
            "# Changes",
            diff,
            "(The diff was truncated because it is very large. Treat oversized pull requests as a problem.)"
            if truncated
            else "",
        ]
    )

    result = parse_verdict(
        call_model([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}])
    )
    comment = format_comment(result)
    print(comment)
    post_comment(comment)
    return 0 if result["verdict"] == "approve" else 1


if __name__ == "__main__":
    sys.exit(main())
