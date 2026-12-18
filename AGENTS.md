# AGENTS.md

Instructions for autonomous agents working on ladystar, a fork of [Ladybird](https://github.com/LadybirdBrowser/ladybird).

There is no human reviewer. A pull request merges itself once two things are green on its latest commit:

- **Ladystar gate**, the CI check: lint, commit message lint, and Linux Release and Sanitizer builds with the full
  test suites.
- **Ladystar review**, a commit status posted by a reviewing agent that did not write the change, following
  [Meta/ladystar/REVIEW.md](Meta/ladystar/REVIEW.md).

Nothing else stands between your change and `master`, so verify your work locally before you push.

## The loop

1. **Pick work.** Fix a `broken-master` issue first if one is open, then an `upstream-conflict` issue, then the
   oldest open issue labelled `agent-ready` that nobody is assigned to. Assign yourself before starting
   (`gh issue edit N --add-assignee @me`) so other agents skip it. If you find a problem outside your task, file an
   `agent-ready` issue for it instead of fixing it in the same pull request.
2. **Branch** from up-to-date `master`: `git switch -c agent/<issue-number>-<short-name> origin/master`.
3. **Change, build, test** (commands below). Add or update tests for every behavior change.
4. **Commit** in upstream's style (see below), one logical change per commit, each commit building on its own.
5. **Open a pull request** with `Fixes #N` in the body and the commands you ran with their results. Auto-merge is
   enabled for you. Do not merge by hand, and never push to `master`.
6. **Get it reviewed.** Start a separate reviewer agent (for example a subagent) with only the pull request number
   and the instruction to follow `Meta/ladystar/REVIEW.md`. Never post a review of your own change. If the reviewer
   requests changes, address every blocking item, push, and get the new commit reviewed again.
7. **Watch CI** (`gh pr checks --watch`). If a check fails, read the log (`gh run view --log-failed`), fix it, and
   push to the same branch (which needs a new review). Do not abandon a red pull request; close it with an
   explanation if the approach is wrong, and put what you learned in the issue.

Never weaken a check to get green: no deleting, skipping, or loosening tests, no editing expectations to match
wrong output, no relaxing lints or CI. Reviewers are told to reject this.

## Build and test

Use the CI container. It has exactly CI's toolchain and dependencies:

```sh
Meta/ladystar/in-ci-container.sh Meta/ladybird.py build              # configure + build (Release preset)
Meta/ladystar/in-ci-container.sh Meta/ladybird.py test               # all tests
Meta/ladystar/in-ci-container.sh Meta/ladybird.py test LibWeb        # tests matching a name
Meta/ladystar/in-ci-container.sh Meta/ladybird.py run test-web -f Text/input/foo.html   # one LibWeb test
Meta/ladystar/in-ci-container.sh Meta/lint-ci.sh                     # every linter CI runs
```

- The first build is slow (vcpkg dependencies, then about 10k C++ and Rust units). Later builds are incremental.
  Build only what you need while iterating: `... ninja -C Build/release <target>` (for example `LibWeb`,
  `test-web`, `test-js`, `TestString`).
- To reproduce a Sanitizer failure from CI, use `--preset Sanitizer` with `build` and `test`.
- Tests that read fixtures need `LADYBIRD_SOURCE_DIR` (the container script sets it).
- Format before committing: `clang-format -i <files>` for C++, `cargo fmt` for Rust, `prettier` for JS/HTML/CSS.
  `Meta/lint-ci.sh` checks all of these.

Full details: [Testing.md](Documentation/Testing.md), [BuildInstructionsLadybird.md](Documentation/BuildInstructionsLadybird.md).

## Tests are required

- **LibWeb:** every fix or feature gets a test in `Tests/LibWeb`. Create one with
  `Tests/LibWeb/add_libweb_test.py <name> <Text|Layout|Ref|Screenshot|Crash>`, then generate its expectation with
  `Meta/ladybird.py run test-web --rebaseline -f Text/input/<name>.html` and **read the expectation to confirm it
  is correct** before committing it.
- **WPT:** if a Web Platform Test covers the change, import it with `Meta/import-wpt-test.py` and commit it with the
  fix. Passing new WPT tests is the best evidence a change is right.
- **LibJS:** `Tests/LibJS` and test262. **Other libraries:** `Tests/<Library>/Test*.cpp` (LibTest).
- Run the tests near your change locally, and the full suite for wide-reaching changes.

## Code rules

Read the relevant document before working in an area. These are upstream's rules and they apply here.

- Style: [CodingStyle.md](Documentation/CodingStyle.md) and [CodePolicy.md](Documentation/CodePolicy.md).
  Idiomatic C++23 with `AK` containers (`Vector`, `String`, `HashMap`, `ErrorOr`, `TRY`), never the standard library
  containers.
- Memory and GC: [SmartPointers.md](Documentation/SmartPointers.md) and [Patterns.md](Documentation/Patterns.md).
  GC-managed objects must be visited in `visit_edges`; the Rust GC lints in `Meta/RustLints` enforce the Rust side.
- LibWeb: [LibWebPatterns.md](Documentation/LibWebPatterns.md). Implement specification algorithms step by step,
  with each step quoted as a comment above its code and a link to the spec section above the function. Match the
  spec's names. Add IDL files as described in [AddNewIDLFile.md](Documentation/AddNewIDLFile.md).
- Generated code: never edit generated output; change the generator under `Meta/Generators` or its input.
- Language: American English, technical tone, no contractions or jokes, in code, comments, and commit messages.
- Scope: touch only what the task needs. No drive-by reformatting, renaming, or moving code.

## Commits and pull requests

Commit titles are `Category: Imperative description`, enforced by `Meta/lint-commit.sh`:

```
LibWeb: Implement the Element.checkVisibility() method

Explain what changed and why, wrapped at 72 characters. Reference the
specification or WPT tests when relevant.
```

- The category is a library, service, or tool (`LibWeb`, `LibJS`, `AK`, `RequestServer`, `CI`, `Meta`, `Tests`);
  combine with `+` (`LibJS+LibWeb: ...`). Capitalize the first word after the colon; no trailing period; no
  `Signed-off-by`; lines at most 72 characters.
- Keep pull requests small and focused. A large pull request is harder for the reviewer to verify, and a revert
  of it costs more.
- Never add merge commits to a pull request; rebase on `origin/master` instead. The only exception is the upstream
  sync branch `ladystar/upstream-sync`, which must stay a merge.

## Upstream

`master` merges upstream Ladybird daily through an automated pull request. To keep those merges clean:

- Prefer changes that upstream would also want, written the way upstream would write them.
- Keep fork-only tooling under `Meta/ladystar/`, `.github/workflows/ladystar-*.yml`, and this file. Do not edit
  upstream's workflow files; they are disabled on this fork.
- When resolving an `upstream-conflict` issue, follow the steps in the issue and keep the resolution minimal.

## Security-sensitive areas

Changes to `Libraries/LibCrypto`, `Libraries/LibTLS`, `Libraries/LibSandbox`, `Libraries/LibIPC`,
`Services/RequestServer`, and anything parsing untrusted input need extra care: write tests that cover malformed
input, and run the Sanitizer preset locally. Never add secrets, tokens, or credentials to the repository.
