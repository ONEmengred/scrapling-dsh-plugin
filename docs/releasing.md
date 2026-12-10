# Release procedure

This is a GitHub-only release process for `@local/scrapling-dsh` in `https://github.com/ONEmengred/scrapling-dsh-plugin`. It is separate from any other plugin in the parent workspace. Never stage the parent workspace as a shortcut; its Git origin may belong to another project. Do not use a historical exposed token, request or print credentials, force-push, overwrite an existing version/tag, or publish to npm.

## Prepare locally

1. Use an isolated clone/worktree whose `origin` is exactly the Scrapling repository. Inspect branch, working tree, tags, and remote before making changes. Keep unrelated files out of the release commit.
2. Update `package.json` using SemVer, update `CHANGELOG.md` and verification evidence, then review the complete diff.
3. Run the Python unit suite, `node --check index.js`, `node --check scripts/release.mjs`, and `python -B scripts/check.py`. Optionally run the opt-in local Chromium fixture with `SCRAPLING_TEST_BROWSERS=1`; do not describe that as platform access validation.
4. Run `node scripts/release.mjs`. The manifest allowlist in `package.json` determines the package contents. Inspect the generated archive listing and `SHA256SUMS`; ensure no workspace policy, VCS internals, credentials, caches, logs, private transcripts, environment files, or unrelated files are included.
5. Keep the archive and checksum in `dist/` locally until reviewed; only publish the intended version artifacts.

## Publish only after local checks

1. Confirm the selected branch is `main`, remote URL is the exact Scrapling repository, and the target `v<version>` tag does not already exist locally or remotely. Stop if any conflict appears; never move an existing tag.
2. Commit the reviewed Scrapling source and docs in the isolated clone, push the commit, create `v<version>` at that exact commit, and push the tag. Never force push.
3. Create a formal GitHub Release for that tag with the `.tgz` and `SHA256SUMS` attached. Use existing secure GitHub/Git authentication only; do not reuse an exposed token. If existing authorization is unavailable, stop after local preparation and state specifically what access is missing.

## Verify remote release

Confirm remote `main` commit and tag resolve to the local release commit; confirm the GitHub Release is published rather than a draft/prerelease; download the two release assets; verify the downloaded archive's SHA-256 against `SHA256SUMS`; inspect package version, entry point, patch, locales, tests, and docs inside the archive. Record commit hash, tag, release URL, filenames and checksum in the delivery record. A local tarball or a queued upload alone is not a completed publication.
