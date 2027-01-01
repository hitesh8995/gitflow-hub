"""GitFlow Hub Windows desktop application (Tk)."""
from __future__ import annotations
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from git_engine import Repo, GitError, clean_env, identity, LOGIN, run

BG='#101722'; PANEL='#182231'; TEXT='#e5edf7'; MUTED='#a6b4c8'; ACCENT='#2563eb'
LOCAL='Local Git identity'

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('GitFlow Hub | Desktop'); self.geometry('1120x760'); self.minsize(900,650)
        self.configure(bg=BG); self.repo=None; self.reviewed=None; self.busy=False; self.events=queue.Queue(); self.controls=[]
        self.repo_text=tk.StringVar(value='No repository selected'); self.branch_text=tk.StringVar(value='—'); self.remote_text=tk.StringVar(value='—')
        self.pusher=tk.StringVar(); self.author=tk.StringVar(value=LOCAL); self.approval=tk.BooleanVar(); self.msg=tk.StringVar(); self.state_text=tk.StringVar(value='Ready · Select a trusted repository')
        self._style(); self._layout(); self.after(100,self._poll); self.protocol('WM_DELETE_WINDOW',self.close)
        self.after(300,self.refresh_accounts)
    def _style(self):
        s=ttk.Style(self); s.theme_use('clam')
        s.configure('.',background=BG,foreground=TEXT,font=('Segoe UI',10),fieldbackground=PANEL)
        s.configure('TFrame',background=BG); s.configure('TLabel',background=BG,foreground=TEXT)
        s.configure('Muted.TLabel',foreground=MUTED); s.configure('Title.TLabel',font=('Segoe UI',23,'bold'))
        s.configure('Section.TLabel',font=('Segoe UI',11,'bold')); s.configure('TButton',background=PANEL,foreground=TEXT,padding=8,borderwidth=0)
        s.map('TButton',background=[('active','#293b53'),('disabled','#19212c')],foreground=[('disabled','#65748a')])
        s.configure('Accent.TButton',background=ACCENT,foreground='white',font=('Segoe UI',10,'bold'))
        s.map('Accent.TButton',background=[('active','#1d4ed8'),('disabled','#293b53')])
        s.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=28,borderwidth=0)
        s.configure('Treeview.Heading',background='#253349',foreground=TEXT,font=('Segoe UI',10,'bold'))
        s.map('Treeview',background=[('selected',ACCENT)],foreground=[('selected','white')])
        s.configure('TEntry',fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT)
        s.configure('TCombobox',fieldbackground=PANEL,foreground=TEXT,arrowcolor=TEXT)
        s.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',TEXT)])
        s.configure('TCheckbutton',background=BG,foreground=TEXT); s.map('TCheckbutton',background=[('active',BG)])
    def button(self,parent,label,fn,accent=False):
        b=ttk.Button(parent,text=label,command=fn,style='Accent.TButton' if accent else 'TButton'); self.controls.append(b); return b
    def label(self,parent,text=None,var=None,style='TLabel'):
        return ttk.Label(parent,text=text,textvariable=var,style=style)
    def _layout(self):
        outer=ttk.Frame(self,padding=20); outer.pack(fill='both',expand=True)
        top=ttk.Frame(outer); top.pack(fill='x'); self.label(top,'GitFlow Hub',style='Title.TLabel').pack(side='left')
        self.label(top,'LOCAL DESKTOP  /  v0.1',style='Muted.TLabel').pack(side='right')
        self.label(outer,'One workspace. Authorized accounts. Reviewed contributions.',style='Muted.TLabel').pack(anchor='w',pady=(0,14))
        row=ttk.Frame(outer); row.pack(fill='x'); self.button(row,'Open repository…',self.open_repo,True).pack(side='left'); self.button(row,'Refresh files',self.refresh_repo).pack(side='left',padx=8)
        self.label(row,var=self.repo_text).pack(side='left',fill='x',expand=True)
        info=ttk.Frame(outer); info.pack(fill='x',pady=(8,10)); self.label(info,'Branch:',style='Muted.TLabel').pack(side='left'); self.label(info,var=self.branch_text).pack(side='left',padx=(6,22)); self.label(info,'Origin:',style='Muted.TLabel').pack(side='left'); self.label(info,var=self.remote_text).pack(side='left',padx=6)
        accounts=ttk.Frame(outer); accounts.pack(fill='x',pady=(0,12)); self.label(accounts,'Push as',style='Section.TLabel').grid(row=0,column=0,sticky='w'); self.label(accounts,'Commit author',style='Section.TLabel').grid(row=0,column=2,sticky='w',padx=(16,0))
        self.push_box=ttk.Combobox(accounts,textvariable=self.pusher,width=24,state='readonly'); self.push_box.grid(row=1,column=0,sticky='ew',pady=4)
        self.button(accounts,'Add account…',self.add_account).grid(row=1,column=1,padx=5)
        self.author_box=ttk.Combobox(accounts,textvariable=self.author,width=25,state='readonly',values=[LOCAL]); self.author_box.grid(row=1,column=2,sticky='ew',padx=(16,0),pady=4)
        self.button(accounts,'Refresh accounts',self.refresh_accounts).grid(row=1,column=3,padx=5)
        self.button(accounts,'Remove account…',self.remove_account).grid(row=1,column=4,padx=5)
        accounts.columnconfigure(0,weight=1); accounts.columnconfigure(2,weight=1)
        self.author_box.bind('<<ComboboxSelected>>',lambda _:self.approval.set(False))
        panes=ttk.Panedwindow(outer,orient='horizontal'); panes.pack(fill='both',expand=True)
        left=ttk.Frame(panes,padding=(0,0,10,0)); right=ttk.Frame(panes); panes.add(left,weight=2); panes.add(right,weight=3)
        lr=ttk.Frame(left); lr.pack(fill='x'); self.label(lr,'Changed files',style='Section.TLabel').pack(side='left'); self.button(lr,'Select all',lambda:self.tree.selection_set(self.tree.get_children())).pack(side='right')
        treeframe=ttk.Frame(left); treeframe.pack(fill='both',expand=True,pady=(6,0))
        self.tree=ttk.Treeview(treeframe,columns=('state','file'),show='headings',selectmode='extended'); self.tree.heading('state',text='Status'); self.tree.heading('file',text='Path'); self.tree.column('state',width=58,stretch=False); self.tree.column('file',width=300)
        scroll=ttk.Scrollbar(treeframe,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set); self.tree.pack(side='left',fill='both',expand=True); scroll.pack(side='right',fill='y'); self.tree.bind('<<TreeviewSelect>>',self.selection_changed)
        self.label(left,'Ctrl / Shift to select multiple files',style='Muted.TLabel').pack(anchor='w',pady=5)
        self.button(right,'Review selected changes',self.review_files,True).pack(anchor='w',pady=(0,6))
        tf=ttk.Frame(right); tf.pack(fill='both',expand=True); self.preview=tk.Text(tf,wrap='none',bg=PANEL,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Consolas',10),state='disabled',height=12)
        sy=ttk.Scrollbar(tf,command=self.preview.yview); sx=ttk.Scrollbar(tf,orient='horizontal',command=self.preview.xview); self.preview.configure(yscrollcommand=sy.set,xscrollcommand=sx.set); self.preview.grid(row=0,column=0,sticky='nsew'); sy.grid(row=0,column=1,sticky='ns'); sx.grid(row=1,column=0,sticky='ew'); tf.rowconfigure(0,weight=1); tf.columnconfigure(0,weight=1)
        self.label(outer,'Commit message',style='Section.TLabel').pack(anchor='w',pady=(10,4)); self.entry=ttk.Entry(outer,textvariable=self.msg); self.entry.pack(fill='x',ipady=6)
        self.check=ttk.Checkbutton(outer,text='The actual contributor reviewed these changes and approved this authorship.',variable=self.approval); self.check.pack(anchor='w',pady=7)
        actions=ttk.Frame(outer); actions.pack(fill='x'); self.button(actions,'Commit selected',lambda:self.do_commit(False)).pack(side='left'); self.button(actions,'Commit + push',lambda:self.do_commit(True),True).pack(side='left',padx=8); self.button(actions,'Push current branch',self.do_push).pack(side='left'); self.button(actions,'Session log',self.show_log).pack(side='right')
        self.label(outer,var=self.state_text,style='Muted.TLabel').pack(anchor='w',pady=(9,0)); self.logs=[]
    def close(self):
        if self.busy:
            messagebox.showinfo('Operation running','Wait for the current operation to finish before closing.'); return
        self.destroy()
    def log(self,message):
        self.logs.append(time.strftime('%H:%M:%S')+'  '+message)
    def show_log(self):
        w=tk.Toplevel(self); w.title('GitFlow Hub | Session log'); w.geometry('760x390'); t=tk.Text(w,bg=PANEL,fg=TEXT,wrap='word'); t.pack(fill='both',expand=True); t.insert('1.0','\n'.join(self.logs) or 'No operations yet.'); t.config(state='disabled')
    def task(self,label,work,done=None):
        if self.busy:return
        self.busy=True; self.state_text.set(label+'…'); self.log(label)
        for b in self.controls:b.state(['disabled'])
        self.push_box.configure(state='disabled'); self.author_box.configure(state='disabled'); self.entry.configure(state='disabled'); self.check.state(['disabled'])
        def worker():
            try:self.events.put((True,work(),done))
            except Exception as e:self.events.put((False,str(e),done))
        threading.Thread(target=worker,daemon=True).start()
    def _poll(self):
        try:
            ok,result,done=self.events.get_nowait(); self.busy=False
            for b in self.controls:b.state(['!disabled'])
            self.push_box.configure(state='readonly'); self.author_box.configure(state='readonly'); self.entry.configure(state='normal'); self.check.state(['!disabled'])
            if ok:
                self.state_text.set('Ready'); self.log('Completed')
                if done:done(result)
            else:
                self.state_text.set('Operation stopped · inspect details'); self.log('Failed: '+result); messagebox.showerror('GitFlow Hub',result)
        except queue.Empty:pass
        self.after(100,self._poll)
    def refresh_accounts(self):
        def work():
            if not shutil.which('gh'):return []
            p=run(['gh','auth','status','--hostname','github.com','--json','hosts'])
            hosts=json.loads(p.stdout).get('hosts') or {}; entries=hosts.get('github.com') or []
            return sorted({x['login'] for x in entries if isinstance(x,dict) and LOGIN.fullmatch(x.get('login',''))})
        def done(accounts):
            previous=self.pusher.get(); self.push_box['values']=accounts; self.pusher.set(previous if previous in accounts else (accounts[0] if accounts else ''))
            self.author_box['values']=[LOCAL,*accounts]
            if self.author.get() not in [LOCAL,*accounts]:self.author.set(LOCAL)
            self.state_text.set(f'{len(accounts)} GitHub account(s) detected' if shutil.which('gh') else 'GitHub CLI not installed · see README')
        self.task('Reading authorized accounts',work,done)
    def add_account(self):
        if not shutil.which('gh'):
            messagebox.showerror('GitHub CLI missing','Install with: winget install --id GitHub.cli -e\nRestart the app.'); return
        if not messagebox.askokcancel('Authorize account','The account owner must be present and approve sign-in in GitHub. Use a browser profile signed in as the correct member. No passwords or tokens should be shared.'):return
        def work():
            env=clean_env(); env.pop('GH_PROMPT_DISABLED',None); env.pop('GIT_TERMINAL_PROMPT',None)
            if os.name!='nt':raise GitError('Use gh auth login in your terminal, then Refresh accounts.')
            p=subprocess.Popen(['gh','auth','login','--hostname','github.com','--git-protocol','https','--web'],env=env,creationflags=subprocess.CREATE_NEW_CONSOLE)
            if p.wait()!=0:raise GitError('GitHub login cancelled or failed.')
        self.task('Waiting for GitHub authorization',work,lambda _:self.refresh_accounts())
    def remove_account(self):
        login=self.pusher.get()
        if not login or not messagebox.askyesno('Remove account',f'Log out {login} from GitHub CLI on this machine? This also affects terminal sessions using that login.'):return
        self.task('Removing account',lambda:run(['gh','auth','logout','--hostname','github.com','--user',login]),lambda _:self.refresh_accounts())
    def open_repo(self):
        path=filedialog.askdirectory(title='Choose your existing Git repository')
        if path:self.load_repo(path)
    def load_repo(self,path):
        self.reviewed=None; self.approval.set(False)
        def work():
            r=Repo(path); branch=r.branch(); changes=r.changes()
            try:remote=r.remote()
            except GitError:remote='No supported HTTPS origin'
            return r,branch,remote,changes
        def done(result):
            self.repo,branch,remote,changes=result; self.repo_text.set(str(self.repo.root)); self.branch_text.set(branch); self.remote_text.set(remote)
            self.tree.delete(*self.tree.get_children()); self.file_paths={}
            for i,c in enumerate(changes):
                k=str(i); self.file_paths[k]=c.path; self.tree.insert('', 'end',iid=k,values=(c.status,c.path))
            self.set_preview('Select changed files and review before committing.'); self.state_text.set(f'{len(changes)} changed file(s) · staged changes must be cleared first')
        self.task('Scanning repository',work,done)
    def refresh_repo(self):
        if self.repo:self.load_repo(self.repo.root)
    def selection_changed(self,_=None):
        if self.reviewed and self.paths()!=self.reviewed.paths:self.reviewed=None; self.approval.set(False); self.set_preview('Selection changed. Review again.')
    def paths(self):
        selected=set(self.tree.selection()); return tuple(self.file_paths[k] for k in self.tree.get_children() if k in selected)
    def set_preview(self,text):
        self.preview.configure(state='normal'); self.preview.delete('1.0','end'); self.preview.insert('1.0',text); self.preview.configure(state='disabled')
    def review_files(self):
        if not self.repo or not self.tree.selection():messagebox.showinfo('Select files','Open a Git repository and select changed files.');return
        paths=self.paths(); repo=self.repo; self.reviewed=None; self.approval.set(False)
        def done(review):
            if self.paths()!=review.paths:self.set_preview('Selection changed during review. Review again.');return
            self.reviewed=review; self.set_preview(review.preview); self.state_text.set(f'Reviewed {len(review.paths)} file(s) on {review.branch}')
        self.task('Preparing change review',lambda:repo.review(paths),done)
    def do_commit(self,push):
        if not self.repo or not self.reviewed or self.paths()!=self.reviewed.paths or not self.approval.get() or not self.msg.get().strip():
            messagebox.showinfo('Review required','Select files, review them, enter a commit message and confirm actual contributor approval.');return
        login=self.pusher.get(); author_login=self.author.get(); repo=self.repo; review=self.reviewed; msg=self.msg.get()
        if push and not login:messagebox.showinfo('Select account','Add and select an authorized GitHub push account.');return
        if push and not messagebox.askyesno('Confirm commit and push',f'Commit {len(review.paths)} reviewed file(s), then push branch {review.branch} as {login}?\n\nPush includes all local commits not already on origin, not just this new commit.'):return
        def work():
            if push:repo.remote(); identity(login)
            author=None if author_login==LOCAL else identity(author_login)
            sha=repo.commit(review,msg,author)
            if push:
                try: output=repo.push(login,review.branch)
                except GitError as e:return sha,False,str(e)
                return sha,True,output
            return sha,None,''
        def done(result):
            sha,pushed,detail=result; self.log(f'Commit {sha} | author {author_login} | push account {login if push else "none"}')
            self.reviewed=None; self.approval.set(False); self.msg.set('')
            if pushed is False:messagebox.showwarning('Commit created; push failed',f'Local commit {sha[:12]} is saved. Do not recommit. Fix the issue and use Push current branch.\n\n{detail}')
            else:messagebox.showinfo('Success',f'Commit {sha[:12]} created.'+ ('\nPush completed.' if pushed else ''))
            self.refresh_repo()
        self.task('Committing and pushing' if push else 'Creating local commit',work,done)
    def do_push(self):
        if not self.repo or not self.pusher.get():messagebox.showinfo('Select repository and account','Choose a repository and an authorized GitHub account.');return
        repo=self.repo; login=self.pusher.get(); branch=self.branch_text.get()
        if not messagebox.askyesno('Confirm push',f'Push all pending local commits on {branch} to origin as {login}?\nNo force push will be used.'):return
        def done(output):self.log(f'Pushed {branch} as {login}'); messagebox.showinfo('Push completed',output or 'Push completed.'); self.refresh_repo()
        self.task('Pushing branch',lambda:repo.push(login,branch),done)

if __name__=='__main__':App().mainloop()
