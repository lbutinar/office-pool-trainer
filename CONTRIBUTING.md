# Git workflow

One rule: **nobody commits directly to `main`.** Everything goes through a pull request. This is enforced
on GitHub (branch protection), so it applies to everyone, every time.

## Day to day
1. `git switch main && git pull`
2. Branch from `main`: `git switch -c <type>/<short-description>`
   (e.g. `feat/drill-library`, `fix/replay-buffer-drift`)
3. Commit small and often.
4. `git push -u origin <branch>` and open a PR into `main`.
5. CI must pass and **1 teammate must approve**. Then **squash and merge**. The branch is deleted automatically.
6. Never force-push to `main`. Force-pushing your own PR branch is fine.

## Branch names
`<type>/<kebab-case-description>` with type one of: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`.

## Commit messages and PR titles
Format: `<type>: <short imperative summary>` (max ~72 chars), e.g. `feat: add straight-in shot drill`.
Because we squash-merge, the **PR title becomes the commit on `main`**, so CI checks the PR title.
Use the same types as branches. Put the "why" in the body.

## Pull requests
- Keep them small and focused: one idea per PR.
- Fill in the PR template. Say how you tested it (a clip, a drill run, a screenshot).
- Draft PRs are welcome for early feedback.
- Review within a working day if you can. Review the idea first, then the details.

## Hygiene
- No large videos or secrets in git (`.gitignore` blocks common video files). Share test clips elsewhere.
- Line endings are normalised by `.gitattributes`; don't fight it.

## One-time setup after cloning
```
scripts/setup-hooks.sh        # or: git config core.hooksPath .githooks
```
The local hooks (block commits on `main`, check commit message format) are a convenience.
GitHub branch protection is the real enforcement.
