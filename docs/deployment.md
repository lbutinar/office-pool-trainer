# Deployment to the table PC

Every merge to `main` updates the app on the table PC and restarts it. No one has to touch the PC.

```
merge to main -> GitHub runs .github/workflows/deploy.yml
              -> the runner on the table PC runs scripts/deploy.ps1
              -> app files are replaced and the replay app restarts
```

## What is where on the PC
| Path | What |
|---|---|
| `C:\apps\office-pool-trainer\app` | Copy of the repo, replaced on every deploy |
| `C:\apps\office-pool-trainer\.venv` | Python environment |
| `C:\apps\office-pool-trainer\config` | Local settings for this PC. Never touched by a deploy, never in git |
| `C:\apps\office-pool-trainer\deployed-version.txt` | Commit that is running now |

The folder is the `-AppDir` argument of both scripts, so it can be changed.

## One-time setup (on the table PC)

1. Install **Git** and **Python 3.12** (with the `py` launcher) for the account that will run the runner.
2. Create the app task. It starts the replay app at logon, in the logged-in user's session so the
   window appears on the screen:
   ```
   powershell -ExecutionPolicy Bypass -File scripts\install-app-task.ps1 -Camera 0 -Delay 10
   ```
   The app starts in full screen. Add `-Stroke <phone stream URL>` for the stroke camera and
   `-ExtraArgs '--rotate 180'` for any other `replay.py` option. Run the script again to change them.
   The phone's address stays in the task on this PC; never put it in the repo.
3. Install the runner. On GitHub open *Settings > Actions > Runners > New self-hosted runner* (Windows) and
   follow the download steps. Then, in the runner folder (for example `C:\actions-runner`):
   ```
   .\config.cmd --url https://github.com/lbutinar/office-pool-trainer --token <ONE-TIME-TOKEN> --labels table-pc --runasservice --windowslogonaccount "<PC-NAME>\<USER>"
   ```
   The registration token is shown on that GitHub page and works once. Never put it in the repo.
   Run the service as the same user as step 2, so the deploy can restart that user's task and find Python.
4. Set the PC to **log in automatically** and to start on its own after a power cut. The replay window needs a
   logged-in desktop.
5. Check *Settings > Actions > Runners*: the runner shows as **Idle**. Merge any PR and watch the *Deploy* run.

## Safety: this repo is public and the runner is a real machine
Anyone can open a pull request, and a workflow in a pull request can run commands. On a self-hosted runner that
means commands on the table PC. So:

- `deploy.yml` triggers **only on `push` to `main`**. Never add `pull_request` or `pull_request_target` to it.
- In *Settings > Actions > General > Fork pull request workflows*, choose **Require approval for all outside
  collaborators**.
- Keep branch protection on `main` (PR, 1 approval, CI green). Only reviewed code reaches the deploy.
- Review any change to `.github/workflows/` and `scripts/deploy.ps1` as carefully as code that runs on your own PC,
  because it does.
- The runner needs no secrets. Do not add any to the repo or the workflow.

## If a deploy fails
Open the failed *Deploy* run on GitHub for the log. The workflow runs the script with
`-ExecutionPolicy Bypass`, so the PC's PowerShell execution policy does not need to change. The old app files stay in place if the dependency install fails.
To deploy by hand from a clone of the repo, run `scripts\deploy.ps1`. To stop auto-deploys, disable the *Deploy*
workflow in the Actions tab or stop the runner service.
