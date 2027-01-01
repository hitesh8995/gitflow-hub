import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from git_engine import Repo, GitError, Account, parse_status, suspicious, identity, run

class RepoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.git('init','-b','main'); self.git('config','user.name','Local Operator'); self.git('config','user.email','operator@example.test')
        self.git('config','commit.gpgsign','false'); self.write('base.txt','original\n'); self.git('add','base.txt'); self.git('commit','-m','initial'); self.repo=Repo(self.root)
    def tearDown(self): self.tmp.cleanup()
    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.root),*args],stderr=subprocess.STDOUT).decode().strip()
    def write(self,name,data):
        p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(data,encoding='utf-8')
    def test_selected_files_only(self):
        self.write('a.txt','A'); self.write('b.txt','B'); self.write('base.txt','changed'); r=self.repo.review(['a.txt','base.txt'])
        self.assertIn('NEW a.txt',r.preview); self.assertIn('+changed',r.preview)
        sha=self.repo.commit(r,'feat: selected files'); self.assertEqual(sha,self.git('rev-parse','HEAD'))
        self.assertEqual({x.path for x in self.repo.changes()},{'b.txt'})
        self.assertEqual(set(self.git('show','--format=','--name-only','HEAD').splitlines()),{'a.txt','base.txt'})
    def test_author_committer_separate(self):
        self.write('a','author work'); self.repo.commit(self.repo.review(['a']),'actual work',Account('member','Contributor','1+member@users.noreply.github.com'))
        self.assertEqual(self.git('log','-1','--format=%an|%ae|%cn|%ce'),'Contributor|1+member@users.noreply.github.com|Local Operator|operator@example.test')
    def test_changed_since_review(self):
        self.write('a','first'); r=self.repo.review(['a']); self.write('a','second')
        with self.assertRaisesRegex(GitError,'changed since review'):self.repo.commit(r,'stale')
        self.assertEqual(self.git('diff','--cached','--name-only'),'')
    def test_existing_staged_changes_preserved(self):
        self.write('a','first'); self.write('b','second'); self.git('add','a')
        with self.assertRaisesRegex(GitError,'already contains staged'):self.repo.review(['b'])
        self.assertEqual(self.git('diff','--cached','--name-only'),'a')
    def test_deletion(self):
        (self.root/'base.txt').unlink(); self.repo.commit(self.repo.review(['base.txt']),'remove file'); self.assertEqual(self.repo.changes(),[])
        self.assertEqual(self.git('show','--format=','--name-status','HEAD'),'D\tbase.txt')
    def test_literal_path(self):
        self.write('space name.txt','A'); self.write('other.txt','B'); self.repo.commit(self.repo.review(['space name.txt']),'literal path')
        self.assertEqual([x.path for x in self.repo.changes()],['other.txt'])
    def test_secret_block(self):
        self.write('.env','example');
        with self.assertRaisesRegex(GitError,'Potential secret'):self.repo.review(['.env'])
        self.assertTrue(suspicious('foo/id_ed25519')); self.assertFalse(suspicious('.env.example'))
    def test_branch_change(self):
        self.write('a','first'); r=self.repo.review(['a']); self.git('switch','-c','another')
        with self.assertRaisesRegex(GitError,'changed since review'):self.repo.commit(r,'stale')
    def test_detached(self):
        self.git('checkout','--detach');
        with self.assertRaisesRegex(GitError,'Detached HEAD'):self.repo.review(['base.txt'])
    def test_remote_validation(self):
        self.git('remote','add','origin','https://github.com/owner/repo.git'); self.assertEqual(self.repo.remote(),'https://github.com/owner/repo.git')
        self.git('remote','set-url','origin','git@github.com:owner/repo.git')
        with self.assertRaisesRegex(GitError,'Only one HTTPS'):self.repo.remote()
    def test_initial_commit(self):
        self.git('switch','--orphan','empty'); self.write('a','new'); self.repo.commit(self.repo.review(['a']),'initial on empty')
        self.assertEqual(self.git('log','-1','--format=%s'),'initial on empty')
    def test_push_uses_selected_token_and_ref(self):
        self.git('remote','add','origin','https://github.com/owner/repo.git')
        original=self.repo.git; captured={}
        def fake_git(*args,**kw):
            if 'push' in args:
                captured.update(args=args,env=kw['env']); return subprocess.CompletedProcess(args,0,b'push ok',b'')
            return original(*args,**kw)
        with patch('git_engine.gh_token',return_value='fake-test-token'),patch('git_engine.identity') as verify,patch.object(self.repo,'git',side_effect=fake_git):
            self.assertEqual(self.repo.push('member','main'),'push ok'); verify.assert_called_once_with('member','fake-test-token')
        self.assertEqual(captured['env']['GH_TOKEN'],'fake-test-token'); self.assertIn('HEAD:refs/heads/main',captured['args']); self.assertNotIn('--force',captured['args']); self.assertNotIn('fake-test-token',captured['args'])
    def test_push_branch_mismatch(self):
        with self.assertRaisesRegex(GitError,'Branch changed'):self.repo.push('member','other')
    def test_status_parser(self):
        self.assertEqual(parse_status(b'?? space name\0 M a\0')[0].path,'space name')
    def test_identity_mismatch(self):
        p=subprocess.CompletedProcess([],0,b'{"login":"other","id":4}',b'')
        with patch('git_engine.run',return_value=p):
            with self.assertRaisesRegex(GitError,'verify'):identity('member','fake')

if __name__=='__main__':unittest.main()
