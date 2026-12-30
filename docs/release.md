# Release and review guide

## How the pipeline works

The [GitHub Actions workflow](../.github/workflows/ci.yml) listens for pushes, pull requests and manual runs. Each job uses a fresh runner and the same source revision. The `needs` links enforce the order. Repository permissions are limited to reading the source.

| Job | Work | What would block the next stage |
| --- | --- | --- |
| Build | Install runtime dependencies, check their compatibility, compile Python, import the app, and validate Compose and Prometheus settings. | A missing package, syntax error, bad import or invalid configuration. |
| Test | Install the test dependencies and run pytest. | A failing assertion or a test that cannot start. |
| Package | Build the image, start Compose, verify the live API and both charts, shut down the stack, and export the tested image. | A failed health check, missing scrape, unexpected count, invalid query or failed upload. |

The output is a compressed Docker image tagged with the commit SHA. Actions retains the artifact for seven days. This is continuous integration with a downloadable package. There is no registry push or automatic deployment to a public host.

## Diagnose a real failure

Open **Actions**, choose the run for your commit, then open the first red job and expand the failing step. Preserve the command, the first actionable error and several lines of context. Redact personal paths, IDs, tokens and environment values. A skipped downstream job is usually a consequence of that failure.

| Failure | Reproduce or inspect |
| --- | --- |
| Dependency or import error | Recreate a Python 3.12 virtual environment and run `python -m pip install -r requirements-dev.txt` followed by `python -m pip check`. |
| Test assertion | Run `python -m pytest -x -vv`. Compare the actual JSON with the expected status and field values. |
| Container never becomes healthy | Run `docker compose config --quiet`, `docker compose ps -a` and `docker compose logs --tail 80 api prometheus grafana`. Read the failed job's service log step. |
| Connection refused or address in use | Check Docker Desktop and port conflicts. Stop any standalone Flask server on 8000 before starting Compose. |
| Target DOWN | Check the job name, the `api:8000` service address, the metrics path and the last error on the targets page. |
| Counters change but no p95 appears | Generate traffic for 30 rounds, allow two or more scrapes and check the last five minutes. Compare `--direct` with the default verification. |
| Artifact is missing | Check that the package job reached `docker image save` and the upload step. Confirm the artifact retention period. |

Change one cause, repeat the failing command locally and review the new run after pushing the fix. Keep the original run URL, the fix commit and the passing run URL for your own notes. A local syntax check cannot establish the result of a hosted Actions run.

## Maintain or roll back a release

When changing a conversion, add a test for the new case and a rejection test for incompatible input. For dependency changes, update the pins together and repeat the tests, image build and monitoring exercise. Keep the last known working image or the Actions artifact before replacing a release.

To restore an earlier image, stop the current stack and extract the downloaded Actions archive. Place its `unit-converter.tar.gz` outside the public repository. Load the image, read the printed tag and assign that tag to the local Compose name. The following example prompts for the exact loaded image tag and replaces only the local application tag.

```bash
docker compose down
docker image load -i ../unit-converter.tar.gz
printf 'Enter the loaded unit-converter image name including its tag: '
read -r old_image
docker image tag "$old_image" unit-converter:local
docker compose up -d --no-build --wait
python3 scripts/verify.py
```

Check the health response, counter changes and latency again. A later build from the current source will replace the local tag. For a lasting source rollback, review the relevant commit and revert it in a new commit.

## Review before publishing

The ZIP contains a source snapshot. Keep working in your own Git checkout if you have one. If you need to start a fresh repository, run `git init -b main` inside the project folder only. Keep the report, evidence and capture helper outside that folder. History checks apply once you have commits.

1. Read the code, run the tests and explain how the demonstration works in your own words. Check the course policy on AI-generated code and keep an accurate disclosure.
2. Keep the report, screenshots, private evidence, keys, access tokens, credentials and student ID out of the public folder. Inspect filenames, file contents, commit history and the author email. A later ignore rule cannot remove information already in Git history.
3. Review `git status --short`, `git ls-files`, `git remote -v` and `git log --all --format=fuller --stat`. Review `git log --all -p` for the actual changes. If a real credential ever appeared, revoke it and clean the history before sharing.
4. Review your own edits with `git diff`. Stage only intended files, inspect `git diff --cached` and commit reviewed changes. Leave the remote unset until this review is complete.

### Publish only after review

The following steps create an external copy. Perform them from the project directory after choosing the correct GitHub account and visibility. Sign in through GitHub's own browser flow. Do not send passwords or tokens in chat.

1. Check the intended owner and repository name on GitHub. If the repository already exists, check its contents and use the existing address. If it contains commits, clone it and review those files before integrating any work. For a new repository, leave automatic README, license and ignore-file creation off. Confirm the course visibility requirement.
2. Copy the repository HTTPS URL and run the commands below if `git remote -v` is empty. Stop if an existing remote points somewhere unexpected.

```bash
printf 'Paste the reviewed GitHub repository HTTPS URL: '
read -r repo_url
git remote add origin "$repo_url"
git remote -v
```

3. Read the destination before running `git push -u origin main`. Check that GitHub displays the intended files, then open **Actions**. Wait for Build, Test and Package to finish. Record the real run URL and artifact name. Confirm that the reviewed repository opens in a signed-out window and shows the intended source files before using its link in a report.

## Private evidence checklist

| Capture from your own run | What the screenshot should establish |
| --- | --- |
| Terminal with pytest | The command, result and number of tests. |
| Compose status and health response | The three healthy services and a live HTTP 200. |
| Conversion request and logs | A correct result, a rejected request, a controlled fault and matching request IDs. |
| Prometheus targets and query | The `converter` target UP and the status counts. |
| Grafana after traffic | Both panel titles, a visible time range, latest counts and latency units. |
| GitHub Actions after publication | The actual revision, job results, package artifact and run URL. |

Keep screenshots unaltered apart from redacting private details. Label any intentional 500 response as a demonstration. Explain why one process shares the metric registry, how the traffic was chosen, what p95 measures, and one limitation or maintenance change you would make. Check the instructor's original rubric for any additional requirements.

## References

- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [GitHub Actions workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
- [Uploading a workflow artifact](https://github.com/actions/upload-artifact)
