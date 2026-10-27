#!/usr/bin/env python3
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox
import os

REPO_DIR = "/home/avgarde-imsi-2/MyAV"

def run_git(args):
    try:
        res = subprocess.run(["git"] + args, cwd=REPO_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        return res.stdout
    except Exception as e:
        return ""

class GitVersionBrowser:
    def __init__(self, root):
        self.root = root
        self.root.title("MyAV - Git Version & File Browser")
        self.root.geometry("1200x750")
        self.root.minsize(900, 600)

        # Main Layout
        self.style = ttk.Style()
        self.style.theme_use("clam")

        # Top Bar
        top_frame = ttk.Frame(root, padding=6)
        top_frame.pack(fill=tk.X)
        ttk.Label(top_frame, text="Repository: /home/avgarde-imsi-2/MyAV", font=("Arial", 11, "bold")).pack(side=tk.LEFT)
        
        # Paned Window (Left: Commits, Middle: Files, Right: Content)
        paned = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        # --- LEFT PANEL: COMMITS ---
        commit_frame = ttk.Labelframe(paned, text="1. Versions / Commits", padding=6)
        paned.add(commit_frame, weight=3)

        self.commit_filter_var = tk.StringVar()
        self.commit_filter_var.trace_add("write", lambda *args: self.filter_commits())
        ttk.Entry(commit_frame, textvariable=self.commit_filter_var).pack(fill=tk.X, pady=(0, 4))

        commit_scroll = ttk.Scrollbar(commit_frame)
        commit_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.commit_tree = ttk.Treeview(commit_frame, columns=("Hash", "Date", "Message"), show="headings", yscrollcommand=commit_scroll.set)
        self.commit_tree.heading("Hash", text="Hash")
        self.commit_tree.heading("Date", text="Date")
        self.commit_tree.heading("Message", text="Commit Message")
        self.commit_tree.column("Hash", width=70, stretch=False)
        self.commit_tree.column("Date", width=85, stretch=False)
        self.commit_tree.column("Message", width=220)
        self.commit_tree.pack(fill=tk.BOTH, expand=True)
        commit_scroll.config(command=self.commit_tree.yview)
        self.commit_tree.bind("<<TreeviewSelect>>", self.on_commit_select)

        # --- MIDDLE PANEL: FILES ---
        file_frame = ttk.Labelframe(paned, text="2. Files in this Version", padding=6)
        paned.add(file_frame, weight=3)

        view_mode_frame = ttk.Frame(file_frame)
        view_mode_frame.pack(fill=tk.X, pady=(0, 4))
        self.view_mode = tk.StringVar(value="changed")
        ttk.Radiobutton(view_mode_frame, text="Changed Files", variable=self.view_mode, value="changed", command=self.refresh_files).pack(side=tk.LEFT, padx=2)
        ttk.Radiobutton(view_mode_frame, text="All Repo Files", variable=self.view_mode, value="all", command=self.refresh_files).pack(side=tk.LEFT, padx=2)

        file_scroll = ttk.Scrollbar(file_frame)
        file_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.file_listbox = tk.Listbox(file_frame, yscrollcommand=file_scroll.set, font=("Courier", 10))
        self.file_listbox.pack(fill=tk.BOTH, expand=True)
        file_scroll.config(command=self.file_listbox.yview)
        self.file_listbox.bind("<<ListboxSelect>>", self.on_file_select)

        # --- RIGHT PANEL: CONTENT & DIFF ---
        content_frame = ttk.Labelframe(paned, text="3. File Content / Diff", padding=6)
        paned.add(content_frame, weight=4)

        ctl_frame = ttk.Frame(content_frame)
        ctl_frame.pack(fill=tk.X, pady=(0, 4))
        self.diff_mode = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctl_frame, text="Show Diff (+ / - changes)", variable=self.diff_mode, command=self.refresh_content).pack(side=tk.LEFT)
        self.current_file_label = ttk.Label(ctl_frame, text="", font=("Arial", 10, "italic"))
        self.current_file_label.pack(side=tk.RIGHT, padx=5)

        text_scroll_y = ttk.Scrollbar(content_frame)
        text_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        text_scroll_x = ttk.Scrollbar(content_frame, orient=tk.HORIZONTAL)
        text_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)

        self.text_view = tk.Text(content_frame, wrap=tk.NONE, yscrollcommand=text_scroll_y.set, xscrollcommand=text_scroll_x.set, font=("Courier", 10), bg="#1e1e1e", fg="#d4d4d4", insertbackground="white")
        self.text_view.pack(fill=tk.BOTH, expand=True)
        text_scroll_y.config(command=self.text_view.yview)
        text_scroll_x.config(command=self.text_view.xview)

        # Tags for diff coloring
        self.text_view.tag_config("add", foreground="#4ec9b0", background="#0e3a2f")
        self.text_view.tag_config("del", foreground="#f14c4c", background="#3e1b1b")
        self.text_view.tag_config("hunk", foreground="#569cd6", font=("Courier", 10, "bold"))
        self.text_view.tag_config("meta", foreground="#808080")

        self.all_commits = []
        self.current_commit = None
        self.current_file = None

        self.load_commits()

    def load_commits(self):
        raw = run_git(["log", "--pretty=format:%h%x09%ad%x09%s", "--date=short", "-n", "200"])
        self.all_commits = []
        for line in raw.strip().split("\n"):
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) >= 3:
                self.all_commits.append((parts[0], parts[1], parts[2]))
        self.filter_commits()

        # Select first commit by default
        children = self.commit_tree.get_children()
        if children:
            self.commit_tree.selection_set(children[0])
            self.commit_tree.focus(children[0])
            self.on_commit_select(None)

    def filter_commits(self, *args):
        query = self.commit_filter_var.get().lower()
        self.commit_tree.delete(*self.commit_tree.get_children())
        for c in self.all_commits:
            if query in c[0].lower() or query in c[1].lower() or query in c[2].lower():
                self.commit_tree.insert("", tk.END, values=c)

    def on_commit_select(self, event):
        sel = self.commit_tree.selection()
        if not sel:
            return
        vals = self.commit_tree.item(sel[0], "values")
        self.current_commit = vals[0]
        self.refresh_files()

    def refresh_files(self):
        if not self.current_commit:
            return
        self.file_listbox.delete(0, tk.END)
        mode = self.view_mode.get()
        if mode == "changed":
            # Files changed in this commit
            raw = run_git(["diff-tree", "--no-commit-id", "--name-status", "-r", self.current_commit])
            for line in raw.strip().split("\n"):
                if line:
                    self.file_listbox.insert(tk.END, line)
        else:
            # All files in the entire repo at this commit
            raw = run_git(["ls-tree", "-r", "--name-only", self.current_commit])
            for line in raw.strip().split("\n"):
                if line:
                    self.file_listbox.insert(tk.END, line)

        if self.file_listbox.size() > 0:
            self.file_listbox.selection_set(0)
            self.on_file_select(None)
        else:
            self.text_view.delete("1.0", tk.END)
            self.current_file_label.config(text="")

    def on_file_select(self, event):
        sel = self.file_listbox.curselection()
        if not sel:
            return
        item = self.file_listbox.get(sel[0])
        # If status prefix exists (e.g. "M\tv5/host/..."), strip it
        if "\t" in item:
            parts = item.split("\t")
            self.current_file = parts[-1]
        else:
            self.current_file = item
        self.current_file_label.config(text=self.current_file)
        self.refresh_content()

    def refresh_content(self):
        if not self.current_commit or not self.current_file:
            return
        self.text_view.delete("1.0", tk.END)

        if self.diff_mode.get():
            # Show diff for this file in this commit
            diff = run_git(["show", f"{self.current_commit}", "--", self.current_file])
            if not diff.strip():
                # If no diff (e.g. browsing all files), show the full file contents
                content = run_git(["show", f"{self.current_commit}:{self.current_file}"])
                self.text_view.insert(tk.END, content)
                return
            for line in diff.split("\n"):
                if line.startswith("+") and not line.startswith("+++"):
                    self.text_view.insert(tk.END, line + "\n", "add")
                elif line.startswith("-") and not line.startswith("---"):
                    self.text_view.insert(tk.END, line + "\n", "del")
                elif line.startswith("@@"):
                    self.text_view.insert(tk.END, line + "\n", "hunk")
                elif line.startswith("diff ") or line.startswith("index ") or line.startswith("---") or line.startswith("+++"):
                    self.text_view.insert(tk.END, line + "\n", "meta")
                else:
                    self.text_view.insert(tk.END, line + "\n")
        else:
            # Show full file content at this commit
            content = run_git(["show", f"{self.current_commit}:{self.current_file}"])
            self.text_view.insert(tk.END, content)

if __name__ == "__main__":
    root = tk.Tk()
    app = GitVersionBrowser(root)
    root.mainloop()
