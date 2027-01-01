# GitFlow Hub — Windows desktop MVP 0.1

A single local Git working tree, multiple authorized GitHub CLI accounts, selective commits, diff review and push. No Java server, Node server, cloud database or Docker required.

## Run on Windows 10/11

1. Extract the ZIP into a folder outside the repository you intend to manage.
2. Install Python 3.10 or newer with Tcl/Tk (python.org), Git for Windows and current GitHub CLI. In PowerShell: `winget install --id Git.Git -e` and `winget install --id GitHub.cli -e`. Reopen the terminal/app after installing. Python can be checked with `py -3 --version` and `py -3 -m tkinter`.
3. Double-click `Launch-GitFlow-Hub.cmd`. If Python is already installed, no pip packages are needed.
4. Optional standalone EXE: double-click `Build-Windows-EXE.cmd` on Windows. This installs PyInstaller into a local build virtual environment and creates `dist\GitFlowHub.exe`. Git and GitHub CLI remain required. The EXE is not signed. No Windows binary is included in this source distribution.

## First repository

Use only trusted local repositories (Git may execute configured hooks, filters and helpers). Give Git your actual local operator identity in the repository if it is not already configured, for example run `git config user.name "Your Name"` and `git config user.email "your verified email"` in its terminal. These identify the local committer; they are not the selected pusher. Verify `git status` is clear of pre-staged files or unfinished merge/rebase operations. The application supports one HTTPS github.com `origin` push URL, not SSH. Check `git remote -v` and repository access. No remote is changed by the app. Branch protection and existing Git hooks are respected.

## Team workflow

- Each actual account owner uses Add account and authorizes their own GitHub account on this computer. Use a separate browser profile or sign out of the previous browser account to avoid authorizing the wrong person. Refresh accounts and confirm the listed username. GitHub CLI owns the stored credentials; it may fall back to plaintext if the OS credential store fails. Check `gh auth status` and avoid using an untrusted/shared Windows login. Remove accounts after the event.
- Open the common repository. Select files using Ctrl/Shift and click Review selected changes. New files show text previews; binary or truncated previews require independent inspection. Use only selected files genuinely contributed by the intended author. If multiple people worked on the same file, use standard Git hunk staging or co-authorship outside this MVP.
- Select Commit author: Local Git identity (default), or an authorized contributor who reviewed and approved the changes. The latter uses the selected account's public GitHub numeric-ID noreply address from the verified GitHub API identity. The committer remains the configured local operator. This does not digitally sign the commit or independently prove who wrote the code.
- Select Push as independently. Enter a meaningful message and confirm actual contributor approval. Commit selected creates a local commit. Commit + push also uploads all pending commits on the branch. Repeat for each member's genuine change set. There is no artificial commit-count equalization, synthetic history, or automatic attribution.
- If push fails after commit, do not commit again. Correct the remote issue and click Push current branch. If staging/commit fails, inspect `git status` and `git log` before retrying. App never resets, force-pushes, or auto-pulls. Use normal Git tools for conflicts, branch changes, or pre-staged changes. Do not run other Git operations or edit the selected files concurrently with an app operation.

## Authentication and privacy

The app uses `gh auth token --user` to obtain the selected account's credential in memory, verifies `/user`, then passes the credential to the Git child process as `GH_TOKEN`. Git's credential helper is overridden for the specific push invocation; no global account switching is required. Tokens are not intentionally written or displayed by the app. Processes and hooks running under your Windows account may be able to access credentials, so this is not an isolation boundary between teammates. The session log is in memory and is not a tamper-proof audit. The secret filename check is a limited guard, not a secret scanner. Do not commit passwords, tokens, keys or private data. No AI service receives your code.

## Scope and tests

Single repository and active branch; sequential manual commit groups; no batch scheduler, PR automation, multi-branch manager, hunk staging or contribution-count dashboard in v0.1. The confirmation checkbox records an operator assertion, not independent teammate authentication. Git and GitHub CLI must be installed and authorized. Live GitHub authentication/push and Windows GUI/EXE execution must be tested on the target PC. Run local engine tests using `py -3 -m unittest discover -s tests -v` from this directory.

Official docs: https://cli.github.com/manual/gh_auth_login · https://cli.github.com/manual/gh_auth_token · https://git-scm.com/docs/git-status
