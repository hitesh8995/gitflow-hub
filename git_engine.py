"""Local Git engine. No shell invocation, token persistence or force pushes."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from dataclasses import dataclass

class GitError(RuntimeError):
    pass

@dataclass(frozen=True)
class Change:
    status: str
    path: str

@dataclass(frozen=True)
class Review:
    branch: str
    head: str
    paths: tuple[str, ...]
    fingerprint: str
    preview: str

@dataclass(frozen=True)
class Account:
    login: str
    name: str
    email: str

LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
REMOTE = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?\Z", re.I)


def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_') and k.upper() not in ('GH_TOKEN', 'GITHUB_TOKEN', 'GH_ENTERPRISE_TOKEN', 'GITHUB_ENTERPRISE_TOKEN', 'GH_HOST', 'GH_DEBUG', 'GH_FORCE_TTY')}
    env.update(GIT_TERMINAL_PROMPT='0', GH_PROMPT_DISABLED='1', GH_NO_UPDATE_NOTIFIER='1', GH_NO_EXTENSION_UPDATE_NOTIFIER='1', NO_COLOR='1')
    return env


def run(args, cwd=None, env=None, allowed=(0,), timeout=90, secret=None):
    if not shutil.which(args[0]):
        raise GitError(f'{args[0]} is not installed or is not on PATH.')
    try:
        p = subprocess.run(args, cwd=cwd, env=env or clean_env(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitError(f'{args[0]} could not finish: {type(e).__name__}. Check the repository before retrying.') from None
    if p.returncode not in allowed:
        message = (p.stderr or p.stdout).decode('utf-8', 'replace').strip()
        if secret:
            message = message.replace(secret, '[redacted]')
        raise GitError(message[-3000:] or f'{args[0]} exited with code {p.returncode}.')
    return p


def gh_token(login):
    if not LOGIN.fullmatch(login):
        raise GitError('Invalid GitHub username.')
    # Token is captured in memory, never printed or written by this application.
    try:
        token = run(['gh','auth','token','--hostname','github.com','--user',login]).stdout.decode().strip()
    except GitError:
        raise GitError(f'Could not access credentials for {login}. Use Add account or check gh auth status.') from None
    if not token:
        raise GitError('GitHub CLI returned no credential.')
    return token


def identity(login, token=None):
    token = token or gh_token(login)
    env = clean_env(); env['GH_TOKEN'] = token
    p = run(['gh','api','--hostname','github.com','user'], env=env, secret=token)
    try:
        data = json.loads(p.stdout)
        actual = data['login']; uid = int(data['id'])
        if actual.lower() != login.lower() or not LOGIN.fullmatch(actual) or uid <= 0:
            raise ValueError()
        name = (data.get('name') or actual).strip()
        if not name or any(c in name for c in '\r\n<>\0'):
            name = actual
        return Account(actual, name, f'{uid}+{actual}@users.noreply.github.com')
    except (ValueError, TypeError, KeyError, AttributeError):
        raise GitError('Could not verify the selected GitHub identity.') from None


def parse_status(raw):
    result = []
    for item in raw.split(b'\0'):
        if not item:
            continue
        if len(item) < 4 or item[2:3] != b' ':
            raise GitError('Unexpected Git status format; refresh with Git CLI.')
        result.append(Change(item[:2].decode('ascii'), item[3:].decode('utf-8', 'surrogateescape')))
    return result


def suspicious(path):
    p = Path(path); n = p.name.lower()
    return (n == '.env' or (n.startswith('.env.') and n not in ('.env.example','.env.sample','.env.template'))
            or n in ('id_rsa','id_ed25519','credentials.json','secrets.json')
            or p.suffix.lower() in ('.pem','.pfx','.p12','.key'))


class Repo:
    def __init__(self, path):
        root = run(['git','-C',str(path),'rev-parse','--show-toplevel']).stdout.decode('utf-8','surrogateescape').strip('\r\n')
        self.root = Path(root).resolve()

    def git(self, *args, allowed=(0,), env=None, timeout=90, secret=None):
        return run(['git','--literal-pathspecs','-C',str(self.root),*args], env=env, allowed=allowed, timeout=timeout, secret=secret)

    def text(self, *args):
        return self.git(*args).stdout.decode('utf-8','replace').strip()

    def branch(self):
        p = self.git('symbolic-ref','--quiet','--short','HEAD',allowed=(0,1))
        if p.returncode:
            raise GitError('Detached HEAD. Switch to a named branch in Git first.')
        return p.stdout.decode().strip()

    def head(self):
        p = self.git('rev-parse','--verify','HEAD',allowed=(0,128))
        return p.stdout.decode().strip() if p.returncode == 0 else '(initial commit)'

    def changes(self):
        return parse_status(self.git('status','--porcelain=v1','-z','--untracked-files=all','--no-renames').stdout)

    def assert_ready(self):
        self.branch()
        for marker in ('MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply','sequencer'):
            location = Path(self.text('rev-parse','--git-path',marker))
            if not location.is_absolute(): location = self.root / location
            if location.exists():
                raise GitError('A merge, rebase or other Git operation is in progress. Finish it outside the app.')
        if self.git('diff','--cached','--quiet',allowed=(0,1)).returncode:
            raise GitError('The index already contains staged changes. Commit or unstage them in Git before using this app.')
        for c in self.changes():
            if 'U' in c.status or c.status in ('AA','DD'):
                raise GitError('Resolve merge conflicts first.')

    def remote(self):
        urls = self.text('remote','get-url','--push','--all','origin').splitlines()
        if len(urls) != 1 or not REMOTE.fullmatch(urls[0]):
            raise GitError('Only one HTTPS github.com push URL named origin is supported. No embedded credentials or SSH URLs.')
        return urls[0]

    def review(self, paths):
        self.assert_ready()
        branch, head = self.branch(), self.head()
        paths = tuple(dict.fromkeys(paths))
        current = {c.path:c.status for c in self.changes()}
        if not paths or any(p not in current for p in paths):
            raise GitError('Select current changed files and refresh if needed.')
        h = hashlib.sha256(); h.update(json.dumps([branch,head,paths],ensure_ascii=True).encode())
        previews=[]
        for p in paths:
            if suspicious(p):
                raise GitError(f'Potential secret file blocked: {p}. Review and handle it outside this app.')
            full = self.root / p
            status = current[p]
            h.update(json.dumps([p,status],ensure_ascii=True).encode())
            if full.is_symlink():
                raise GitError(f'Symbolic links are not supported in this MVP: {p}')
            if full.is_dir():
                raise GitError(f'Submodules/directories are not supported: {p}')
            if full.exists():
                if not full.is_file(): raise GitError(f'Not a regular file: {p}')
                with full.open('rb') as stream:
                    first = stream.read(16001); h.update(first)
                    while chunk := stream.read(1024*1024): h.update(chunk)
                h.update(str(full.stat().st_mode).encode())
            else:
                first = b''; h.update(b'<deleted>')
            if status == '??':
                text = '[binary file: inspect separately]' if b'\0' in first else first[:16000].decode('utf-8','replace')
                if len(first)>16000: text += '\n[preview truncated; inspect full file separately]'
                previews.append(f'NEW {p}\n{text}')
            else:
                diff = self.git('diff','--no-ext-diff','--no-textconv','--',p).stdout
                h.update(diff)
                text = diff[:50000].decode('utf-8','replace')
                if len(diff)>50000: text += '\n[diff truncated; inspect full diff separately]'
                previews.append(f'{status} {p}\n{text}')
        return Review(branch,head,paths,h.hexdigest(),'\n\n'.join(previews))

    def commit(self, review, message, author=None):
        if not message.strip() or '\0' in message:
            raise GitError('Enter a non-empty commit message.')
        # Git uses the local operator's configured committer. Author is independent.
        self.text('var','GIT_COMMITTER_IDENT')
        latest = self.review(review.paths)
        if latest.fingerprint != review.fingerprint:
            raise GitError('Files, branch or HEAD changed since review. Review again before committing.')
        # Stage explicit literal paths only. Never reset a user's index on failure.
        try:
            self.git('add','--',*review.paths)
            staged = self.git('diff','--cached','--name-only','--no-renames','-z').stdout
            names = {x.decode('utf-8','surrogateescape') for x in staged.split(b'\0') if x}
            if names != set(review.paths) or self.head()!=review.head or self.branch()!=review.branch:
                raise GitError('Staged paths or branch changed unexpectedly. Inspect the Git index.')
            args = ['commit','-m',message.strip()]
            if author:
                args += ['--author',f'{author.name} <{author.email}>']
            self.git(*args,timeout=120)
        except GitError as e:
            raise GitError(f'{e}\nGit may have staged files or created a commit. Check git status and git log before retrying; no automatic reset was performed.') from None
        return self.head()

    def push(self, login, expected_branch=None):
        branch = self.branch()
        if expected_branch and branch != expected_branch:
            raise GitError('Branch changed before push. Push cancelled.')
        self.remote()
        token = gh_token(login)
        identity(login,token)
        env = clean_env(); env['GH_TOKEN'] = token
        # Per-process helper overrides normal credential helpers. No global account switch.
        # Explicit branch ref and no force; remote permissions and hooks still apply.
        p = self.git('-c','credential.helper=','-c','credential.https://github.com.helper=',
                     '-c','credential.https://github.com.helper=!gh auth git-credential',
                     'push','--porcelain','origin',f'HEAD:refs/heads/{branch}',
                     env=env, timeout=180, secret=token)
        return (p.stdout+p.stderr).decode('utf-8','replace').replace(token,'[redacted]').strip()
