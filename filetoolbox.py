# -*- coding: utf-8 -*-
"""
FileToolbox - 3-in-1 Windows utility (Batch Rename / PDF Merge+Split / Duplicate Finder)
Offline tools. One-time license activation (Gumroad key). Trial: 3 items per operation.
"""
import os, re, json, hashlib, threading, shutil
import urllib.request, urllib.error
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP = "FileToolbox"
SERVER = "https://smartreply-api.onrender.com"
CFG = Path.home() / ".filetoolbox.json"
TRIAL_LIMIT = 3

# ---------------- core: rename ----------------
def plan_renames(folder, pattern, replacement, use_regex=False, prefix="", suffix="", start_num=None):
    folder = Path(folder)
    files = sorted([f for f in folder.iterdir() if f.is_file()])
    plans, used = [], set()
    n = start_num
    for f in files:
        stem, ext = f.stem, f.suffix
        new_stem = stem
        if pattern:
            try:
                new_stem = re.sub(pattern, replacement, stem) if use_regex else stem.replace(pattern, replacement)
            except re.error:
                raise ValueError("Invalid regex 正则表达式无效")
        if n is not None:
            new_stem = f"{new_stem}_{n:03d}"; n += 1
        new_name = f"{prefix}{new_stem}{suffix}{ext}"
        base = new_name; i = 1
        while new_name.lower() in used or ((folder / new_name).exists() and (folder / new_name) != f):
            new_name = f"{Path(base).stem}_{i}{ext}"; i += 1
        used.add(new_name.lower())
        if new_name != f.name:
            plans.append((str(f), new_name))
    return plans

def apply_renames(plans):
    done = 0
    for old, new_name in plans:
        p = Path(old); p.rename(p.with_name(new_name)); done += 1
    return done

# ---------------- core: pdf ----------------
def pdf_merge(paths, out_path):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(); total = 0
    for p in paths:
        r = PdfReader(p)
        for pg in r.pages: w.add_page(pg); total += 1
    with open(out_path, "wb") as f: w.write(f)
    return total

def pdf_split(path, out_dir, ranges=None):
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(path); n = len(r.pages)
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(path).stem; outs = []
    if not ranges:
        for i in range(n):
            w = PdfWriter(); w.add_page(r.pages[i])
            op = out_dir / f"{stem}_p{i+1}.pdf"
            with open(op, "wb") as f: w.write(f)
            outs.append(str(op))
    else:
        for part in str(ranges).split(","):
            part = part.strip()
            if not part: continue
            if "-" in part:
                a, b = part.split("-"); a, b = int(a), int(b)
            else:
                a = b = int(part)
            a, b = max(1, a), min(n, b)
            if a > b: continue
            w = PdfWriter()
            for i in range(a - 1, b): w.add_page(r.pages[i])
            op = out_dir / f"{stem}_p{a}-{b}.pdf"
            with open(op, "wb") as f: w.write(f)
            outs.append(str(op))
    return outs

# ---------------- core: duplicates ----------------
def find_duplicates(folder, recursive=True):
    folder = Path(folder)
    it = folder.rglob("*") if recursive else folder.iterdir()
    by_size = {}
    for f in it:
        try:
            if f.is_file(): by_size.setdefault(f.stat().st_size, []).append(f)
        except OSError:
            continue
    groups = []
    for size, fs in by_size.items():
        if len(fs) < 2: continue
        by_hash = {}
        for f in fs:
            h = hashlib.md5()
            try:
                with open(f, "rb") as fp:
                    for chunk in iter(lambda: fp.read(1 << 20), b""): h.update(chunk)
            except OSError:
                continue
            by_hash.setdefault(h.hexdigest(), []).append(f)
        for hs, dup in by_hash.items():
            if len(dup) > 1: groups.append([str(p) for p in sorted(dup)])
    return groups

def quarantine_duplicates(groups, keep_first=True):
    moved = 0
    for g in groups:
        for p in (g[1:] if keep_first else g):
            src = Path(p)
            qdir = src.parent / "_duplicates"
            qdir.mkdir(exist_ok=True)
            dst = qdir / src.name; i = 1
            while dst.exists():
                dst = qdir / f"{src.stem}_{i}{src.suffix}"; i += 1
            shutil.move(str(src), str(dst)); moved += 1
    return moved

# ---------------- license ----------------
def load_cfg():
    try: return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception: return {}

def save_cfg(d):
    try: CFG.write_text(json.dumps(d), encoding="utf-8")
    except Exception: pass

def activate_key(key):
    req = urllib.request.Request(SERVER + "/v1/activate", data=b"{}", method="POST")
    req.add_header("Authorization", "Bearer " + key.strip())
    req.add_header("content-type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read().decode())
            return bool(j.get("ok")), j.get("plan", "")
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read().decode("utf-8", "ignore")).get("error", "")
        except Exception: msg = "HTTP %d" % e.code
        raise RuntimeError(msg or ("HTTP %d" % e.code))
    except urllib.error.URLError as e:
        raise RuntimeError("Network error 网络错误: " + str(getattr(e, "reason", e)))

# ---------------- GUI ----------------
class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.activated = bool(self.cfg.get("activated"))
        root.geometry("760x560")
        root.minsize(680, 480)
        self.update_title()

        bar = tk.Frame(root); bar.pack(fill="x", padx=10, pady=(8, 0))
        self.lic_label = tk.Label(bar, fg="#4F46E5", cursor="hand2",
            text=("Licensed ✓ 已激活" if self.activated else "Trial (3 items/op) — click to activate 试用版,点此激活"))
        self.lic_label.pack(side="right")
        self.lic_label.bind("<Button-1>", lambda e: self.show_activation())

        nb = ttk.Notebook(root); nb.pack(fill="both", expand=True, padx=10, pady=8)
        self.tab_rename(nb); self.tab_pdf(nb); self.tab_dup(nb)

        self.status = tk.Label(root, anchor="w", fg="#555555")
        self.status.pack(fill="x", padx=12, pady=(0, 8))

    def update_title(self):
        self.root.title(APP + (" — Licensed" if self.activated else " — Trial 试用版"))

    def set_status(self, t): self.status.config(text=t)

    def limit(self, items, what):
        if self.activated or len(items) <= TRIAL_LIMIT: return items
        self.set_status(f"Trial: only {TRIAL_LIMIT} {what} processed. 试用版每次最多 {TRIAL_LIMIT} 个,激活解锁全部")
        return items[:TRIAL_LIMIT]

    def show_activation(self):
        win = tk.Toplevel(self.root); win.title("Activate 激活"); win.geometry("440x190"); win.transient(self.root)
        tk.Label(win, text="Enter your license key (on your Gumroad receipt)\n输入激活码(在 Gumroad 购买收据里)").pack(pady=(14, 6))
        ent = tk.Entry(win, width=42, font=("Consolas", 10)); ent.pack(pady=4)
        msg = tk.Label(win, fg="#666666"); msg.pack(pady=2)
        def do():
            key = ent.get().strip()
            if not key: msg.config(text="Key required 请输入"); return
            msg.config(text="Verifying... 验证中…")
            def work():
                try:
                    ok, plan = activate_key(key)
                    def good():
                        self.cfg.update({"activated": True, "key": key, "plan": plan}); save_cfg(self.cfg)
                        self.activated = True; self.update_title()
                        self.lic_label.config(text="Licensed ✓ 已激活")
                        msg.config(text="Activated! 激活成功"); win.after(800, win.destroy)
                    win.after(0, good)
                except Exception as e:
                    emsg = str(e)
                    win.after(0, lambda: msg.config(text=emsg))
            threading.Thread(target=work, daemon=True).start()
        tk.Button(win, text="Activate 激活", command=do).pack(pady=6)

    def tab_rename(self, nb):
        f = tk.Frame(nb); nb.add(f, text=" Rename 批量重命名 ")
        top = tk.Frame(f); top.pack(fill="x", pady=6, padx=8)
        self.rn_dir = tk.StringVar()
        tk.Entry(top, textvariable=self.rn_dir).pack(side="left", fill="x", expand=True)
        tk.Button(top, text="Folder 选文件夹", command=lambda: self.rn_dir.set(filedialog.askdirectory() or self.rn_dir.get())).pack(side="left", padx=6)
        g = tk.Frame(f); g.pack(fill="x", padx=8)
        self.rn_find, self.rn_rep, self.rn_pre, self.rn_suf = (tk.StringVar() for _ in range(4))
        self.rn_regex, self.rn_num = tk.BooleanVar(), tk.BooleanVar()
        labs = [("Find 查找", self.rn_find), ("Replace 替换为", self.rn_rep), ("Prefix 前缀", self.rn_pre), ("Suffix 后缀", self.rn_suf)]
        for i, (lab, var) in enumerate(labs):
            tk.Label(g, text=lab).grid(row=i // 2, column=(i % 2) * 2, sticky="e", padx=4, pady=3)
            tk.Entry(g, textvariable=var, width=24).grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="we", pady=3)
        tk.Checkbutton(g, text="Regex 正则", variable=self.rn_regex).grid(row=2, column=1, sticky="w")
        tk.Checkbutton(g, text="Number 加序号(001…)", variable=self.rn_num).grid(row=2, column=3, sticky="w")
        btns = tk.Frame(f); btns.pack(fill="x", padx=8, pady=4)
        tk.Button(btns, text="Preview 预览", command=self.rn_preview).pack(side="left")
        tk.Button(btns, text="Apply 执行", command=self.rn_apply).pack(side="left", padx=8)
        self.rn_list = tk.Listbox(f); self.rn_list.pack(fill="both", expand=True, padx=8, pady=6)
        self._rn_plans = []

    def rn_preview(self):
        d = self.rn_dir.get().strip()
        if not d or not Path(d).is_dir(): self.set_status("Pick a folder 先选文件夹"); return
        try:
            plans = plan_renames(d, self.rn_find.get(), self.rn_rep.get(), self.rn_regex.get(),
                                 self.rn_pre.get(), self.rn_suf.get(), 1 if self.rn_num.get() else None)
        except ValueError as e:
            self.set_status(str(e)); return
        plans = self.limit(plans, "files")
        self._rn_plans = plans
        self.rn_list.delete(0, "end")
        for old, new in plans: self.rn_list.insert("end", f"{Path(old).name}  ->  {new}")
        self.set_status(f"{len(plans)} file(s) will be renamed 将重命名 {len(plans)} 个" if plans else "Nothing to rename 没有需要改名的文件")

    def rn_apply(self):
        if not self._rn_plans: self.set_status("Preview first 先点预览"); return
        if not messagebox.askyesno(APP, f"Rename {len(self._rn_plans)} file(s)? 确认重命名?"): return
        n = apply_renames(self._rn_plans); self._rn_plans = []
        self.rn_list.delete(0, "end"); self.set_status(f"Done 完成: {n} renamed")

    def tab_pdf(self, nb):
        f = tk.Frame(nb); nb.add(f, text=" PDF 合并/拆分 ")
        m = tk.LabelFrame(f, text="Merge 合并"); m.pack(fill="x", padx=8, pady=6)
        self.pdf_files = []
        self.pdf_label = tk.Label(m, text="No files 未选择", anchor="w"); self.pdf_label.pack(fill="x", padx=6)
        r = tk.Frame(m); r.pack(fill="x", padx=6, pady=4)
        tk.Button(r, text="Pick PDFs 选多个PDF", command=self.pdf_pick).pack(side="left")
        tk.Button(r, text="Merge 合并导出", command=self.pdf_do_merge).pack(side="left", padx=8)
        s = tk.LabelFrame(f, text="Split 拆分"); s.pack(fill="x", padx=8, pady=6)
        self.sp_file = tk.StringVar(); self.sp_rng = tk.StringVar()
        r2 = tk.Frame(s); r2.pack(fill="x", padx=6, pady=3)
        tk.Entry(r2, textvariable=self.sp_file).pack(side="left", fill="x", expand=True)
        tk.Button(r2, text="Pick PDF 选PDF", command=lambda: self.sp_file.set(filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")]) or self.sp_file.get())).pack(side="left", padx=6)
        r3 = tk.Frame(s); r3.pack(fill="x", padx=6, pady=3)
        tk.Label(r3, text="Pages 页码(如 1-3,5; 空=每页一份)").pack(side="left")
        tk.Entry(r3, textvariable=self.sp_rng, width=18).pack(side="left", padx=6)
        tk.Button(r3, text="Split 拆分", command=self.pdf_do_split).pack(side="left", padx=8)

    def pdf_pick(self):
        fs = filedialog.askopenfilenames(filetypes=[("PDF", "*.pdf")])
        if fs:
            self.pdf_files = list(self.limit(list(fs), "PDFs"))
            self.pdf_label.config(text=f"{len(self.pdf_files)} file(s): " + ", ".join(Path(p).name for p in self.pdf_files))

    def pdf_do_merge(self):
        if len(self.pdf_files) < 2: self.set_status("Pick 2+ PDFs 至少选两个"); return
        out = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if not out: return
        try: n = pdf_merge(self.pdf_files, out)
        except Exception as e: self.set_status("Error: " + str(e)); return
        self.set_status(f"Merged {n} pages -> {Path(out).name} 合并完成")

    def pdf_do_split(self):
        p = self.sp_file.get().strip()
        if not p or not Path(p).is_file(): self.set_status("Pick a PDF 先选文件"); return
        out_dir = filedialog.askdirectory()
        if not out_dir: return
        try: outs = pdf_split(p, out_dir, self.sp_rng.get().strip() or None)
        except Exception as e: self.set_status("Error: " + str(e)); return
        outs = self.limit(outs, "parts")
        self.set_status(f"Split done 拆分完成: {len(outs)} file(s)")

    def tab_dup(self, nb):
        f = tk.Frame(nb); nb.add(f, text=" Duplicates 重复文件 ")
        top = tk.Frame(f); top.pack(fill="x", pady=6, padx=8)
        self.dp_dir = tk.StringVar()
        tk.Entry(top, textvariable=self.dp_dir).pack(side="left", fill="x", expand=True)
        tk.Button(top, text="Folder 选文件夹", command=lambda: self.dp_dir.set(filedialog.askdirectory() or self.dp_dir.get())).pack(side="left", padx=6)
        tk.Button(top, text="Scan 扫描", command=self.dp_scan).pack(side="left")
        tk.Button(top, text="Move dups 移走重复", command=self.dp_move).pack(side="left", padx=6)
        self.dp_list = tk.Listbox(f); self.dp_list.pack(fill="both", expand=True, padx=8, pady=6)
        self._groups = []

    def dp_scan(self):
        d = self.dp_dir.get().strip()
        if not d or not Path(d).is_dir(): self.set_status("Pick a folder 先选文件夹"); return
        self.set_status("Scanning... 扫描中…"); self.dp_list.delete(0, "end")
        def work():
            groups = find_duplicates(d)
            def show():
                self._groups = self.limit(groups, "groups")
                for gi, g in enumerate(self._groups, 1):
                    self.dp_list.insert("end", f"-- Group {gi} ({len(g)} files) --")
                    for p in g: self.dp_list.insert("end", "   " + p)
                self.set_status(f"{len(self._groups)} duplicate group(s) 共 {len(self._groups)} 组重复(保留每组第1个)")
            self.root.after(0, show)
        threading.Thread(target=work, daemon=True).start()

    def dp_move(self):
        if not self._groups: self.set_status("Scan first 先扫描"); return
        if not messagebox.askyesno(APP, "Move duplicates to _duplicates folders? 把重复文件移入 _duplicates 文件夹?(不删除,可手动恢复)"): return
        n = quarantine_duplicates(self._groups); self._groups = []
        self.dp_list.delete(0, "end"); self.set_status(f"Moved {n} duplicate file(s) 已移走 {n} 个")

def main():
    try:
        from ctypes import windll; windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
