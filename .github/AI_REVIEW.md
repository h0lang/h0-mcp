# AI review and automatic integration

This repository provisions the native and snapshot checks for the [H0 review controller](https://github.com/h0lang/h0/blob/main/.github/AI_REVIEW.md). A trusted local operator selects its fixed `h0-mcp` profile. PR content cannot choose the required-check policy.

The profile requires all three GitHub Actions checks:

- `Linux x64 (Build + Protocol Tests + Benchmark)`
- `Windows x64 (Build + Protocol Tests)`
- `Released container compatibility`

The native `ci.yml` runs on the PR head. Independently, the controller dispatches `ai-snapshot-ci.yml` from the reviewed main revision and passes the exact synthetic merge SHA. Each snapshot job validates its checkout, verifies that the merge has two parents and that its first parent is the workflow source revision, then tests it. The released-container job runs separately from candidate-controlled native test and benchmark scripts.

GitHub attributes snapshot checks to the workflow dispatch revision. The controller expects that separation: it binds the run's source SHA to the reviewed base, the run title and each trusted checkout log to the requested merge, and the native CI suite to the actual PR head. Matching job names alone cannot satisfy its integration gate. It does not use GitHub's native auto-merge setting.

Before enabling integration, independently validate this initial snapshot workflow with an actual two-parent PR merge. Configure strict main-branch protection requiring these three contexts from the GitHub Actions app, enforce protection for administrators, and disable force pushes and deletion. The controller will hold integration if those protections are absent or if the PR changes the trusted snapshot workflow.

Use a separate runtime directory for the side-repository worker:

```powershell
python -B .github/scripts/review_local.py --repo h0lang/h0-mcp --profile h0-mcp --runtime D:/Codex/h0-mcp-review-runtime --watch
```

Run that command from an H0 compiler checkout containing the review controller, with its Python dependencies and an existing Codex login. `--review-only --pr NUMBER` publishes a verdict without integration. An AI rejection leaves findings on the PR; approval waits for the immutable native and snapshot checks. The local machine and signed-in worker must remain running for continuous processing.
