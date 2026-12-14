#!/usr/bin/env python3
import argparse
import csv
import heapq
import html
import json
import os
import threading
import webbrowser
from collections import defaultdict
from datetime import datetime, timezone
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

TOP_COUNT = 250
TOP_FOLDERS = 100


def format_bytes(value):
    value = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024


def category_for(extension):
    ext = extension.lower()
    groups = {
        "Documents": {".doc", ".docx", ".pdf", ".txt", ".rtf", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".odt"},
        "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".svg", ".webp", ".raw"},
        "Video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
        "Audio": {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma"},
        "Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".iso"},
        "Installers": {".msi", ".exe", ".msix", ".msixbundle", ".appx", ".appxbundle"},
        "Development": {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".dll", ".pdb", ".class", ".jar"},
    }
    for name, extensions in groups.items():
        if ext in extensions:
            return name
    return "Other"


def app_name_for(path, roots):
    normalized = os.path.abspath(path)
    norm_normalized = os.path.normcase(normalized)
    for root in roots:
        root = os.path.abspath(root)
        norm_root = os.path.normcase(root)
        if norm_normalized == norm_root or not norm_normalized.startswith(norm_root + os.sep):
            continue
        relative = os.path.relpath(normalized, root)
        first = relative.split(os.sep)[0]
        if first:
            return first
    return "Unknown"


def scan_roots(roots, excluded_paths=None):
    top_files = []
    folder_totals = defaultdict(int)
    category_totals = defaultdict(int)
    app_totals = defaultdict(int)
    errors = []
    file_count = 0
    dir_count = 0
    total_bytes = 0
    seen_files = set()
    seen_dirs = set()

    excluded = {
        os.path.normcase(os.path.abspath(path))
        for path in (excluded_paths or [])
    }

    def is_excluded(path):
        normalized = os.path.normcase(os.path.abspath(path))
        return any(
            normalized == excluded_path or normalized.startswith(excluded_path + os.sep)
            for excluded_path in excluded
        )

    program_roots = set()
    for root in roots:
        normalized = os.path.abspath(root)
        root_name = os.path.basename(normalized).lower()
        if root_name in {"program files", "program files (x86)", "windowsapps"}:
            program_roots.add(os.path.normcase(normalized))
        candidates = [
            os.path.join(normalized, "Program Files"),
            os.path.join(normalized, "Program Files (x86)"),
            os.path.join(normalized, "WindowsApps"),
        ]
        program_roots.update(
            os.path.normcase(candidate)
            for candidate in candidates
            if os.path.isdir(candidate)
        )

    def add_file(path, size, stop):
        nonlocal file_count, total_bytes
        normalized = os.path.normcase(os.path.abspath(path))
        if normalized in seen_files or is_excluded(path):
            return
        seen_files.add(normalized)
        file_count += 1
        total_bytes += size
        category = category_for(os.path.splitext(path)[1])
        item = {"path": path, "size": size, "category": category}

        if len(top_files) < TOP_COUNT:
            heapq.heappush(top_files, (size, path, item))
        elif size > top_files[0][0]:
            heapq.heapreplace(top_files, (size, path, item))

        category_totals[category] += size

        current = os.path.dirname(path)
        stop = os.path.abspath(stop)
        while True:
            folder_totals[current] += size
            if os.path.normcase(current) == os.path.normcase(stop):
                break
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent

        app_name = app_name_for(path, program_roots)
        if app_name != "Unknown":
            app_totals[app_name] += size

    for root in roots:
        root = os.path.abspath(root)
        if not os.path.exists(root):
            errors.append({"path": root, "error": "Path does not exist"})
            continue
        if is_excluded(root):
            continue
        if os.path.isfile(root):
            try:
                size = os.path.getsize(root)
                add_file(root, size, os.path.dirname(root))
            except OSError as exc:
                errors.append({"path": root, "error": str(exc)})
            continue

        stack = [root]
        while stack:
            directory = stack.pop()
            normalized_directory = os.path.normcase(os.path.abspath(directory))
            if normalized_directory in seen_dirs or is_excluded(directory):
                continue
            seen_dirs.add(normalized_directory)
            dir_count += 1
            try:
                entries = list(os.scandir(directory))
            except OSError as exc:
                errors.append({"path": directory, "error": str(exc)})
                continue

            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue

                    size = entry.stat(follow_symlinks=False).st_size
                    add_file(entry.path, size, root)
                except OSError as exc:
                    errors.append({"path": entry.path, "error": str(exc)})

    top_file_items = [item for _, _, item in sorted(top_files, reverse=True)]
    top_folder_items = [
        {"path": path, "size": size}
        for path, size in sorted(folder_totals.items(), key=lambda pair: pair[1], reverse=True)[:TOP_FOLDERS]
    ]
    top_app_items = [
        {"name": name, "size": size}
        for name, size in sorted(app_totals.items(), key=lambda pair: pair[1], reverse=True)[:100]
    ]

    return {
        "scan": {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "roots": [os.path.abspath(path) for path in roots],
            "file_count": file_count,
            "directory_count": dir_count,
            "total_file_bytes": total_bytes,
            "top_file_limit": TOP_COUNT,
            "top_folder_limit": TOP_FOLDERS,
            "error_count": len(errors),
        },
        "top_files": top_file_items,
        "top_folders": top_folder_items,
        "top_apps": top_app_items,
        "categories": [
            {"name": name, "size": size}
            for name, size in sorted(category_totals.items(), key=lambda pair: pair[1], reverse=True)
        ],
        "errors": errors[:1000],
    }


def write_json(data, output):
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def write_csv(data, output):
    with open(output, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rank", "path", "size_bytes", "size", "category"])
        for rank, item in enumerate(data["top_files"], 1):
            writer.writerow([rank, item["path"], item["size"], format_bytes(item["size"]), item["category"]])


def bar_list(items, label_key, size_key):
    if not items:
        return "<p>No data.</p>"
    maximum = max(item[size_key] for item in items) or 1
    rows = []
    for item in items:
        width = max(1, round(item[size_key] / maximum * 100))
        label = html.escape(str(item[label_key]))
        rows.append(
            f'<div class="row"><div class="label" title="{label}">{label}</div>'
            f'<div class="track"><div class="bar" style="width:{width}%"></div></div>'
            f'<div class="size">{format_bytes(item[size_key])}</div></div>'
        )
    return "".join(rows)


def write_html(data, output):
    scan = data["scan"]
    title = "Drive Storage Analysis"
    content = f"""
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
:root{{color-scheme:light;--navy:#0f172a;--blue:#0369a1;--ink:#020617;--muted:#475569;--line:#e2e8f0;--surface:#fff;--ground:#f8fafc}}
*{{box-sizing:border-box}}body{{font-family:"Segoe UI",Inter,Arial,sans-serif;margin:0;background:var(--ground);color:var(--ink)}}main{{max-width:1184px;margin:auto;padding:32px 24px 48px}}
header{{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;margin-bottom:24px}}h1{{font-size:32px;line-height:1.15;margin:0 0 8px}}h2{{font-size:20px;margin:32px 0 12px}}.meta{{color:var(--muted);font-size:14px}}
.safe{{display:inline-flex;align-items:center;border:1px solid #bae6fd;border-radius:999px;background:#f0f9ff;color:#075985;padding:8px 12px;font-size:13px;font-weight:700;white-space:nowrap}}
.cards{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0 28px}}.card{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:16px}}.card span{{display:block;color:var(--muted);font-size:13px;font-weight:600}}.card strong{{display:block;font-size:25px;line-height:1.2;margin-top:8px;font-variant-numeric:tabular-nums}}
.note{{background:#f0f9ff;border:1px solid #bae6fd;border-left:4px solid var(--blue);padding:12px 14px;border-radius:8px;color:#075985}}
.panel{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:18px}}
.row{{display:grid;grid-template-columns:minmax(180px,35%) 1fr 104px;align-items:center;gap:12px;padding:7px 0}}.label{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px}}.track{{background:#edf2f7;height:8px;border-radius:999px;overflow:hidden}}.bar{{height:8px;background:var(--blue);border-radius:999px}}.size{{text-align:right;font-size:13px;font-weight:700;font-variant-numeric:tabular-nums}}
@media(max-width:700px){{main{{padding:20px 16px 36px}}header{{align-items:flex-start;flex-direction:column}}h1{{font-size:26px}}.cards{{grid-template-columns:repeat(2,minmax(0,1fr))}}.row{{grid-template-columns:minmax(112px,42%) 1fr 72px;gap:8px}}.size{{font-size:12px}}}}
@media(max-width:390px){{.cards{{grid-template-columns:1fr}}}}
</style></head><body><main>
<header><div><h1>{title}</h1><p class="meta">Generated {html.escape(scan["started_at"])} | Read-only scan</p></div><span class="safe">No files changed</span></header>
<div class="note">This report does not delete or move files. Review it before taking any cleanup action.</div>
<div class="cards">
<div class="card"><span>Files scanned</span><strong>{scan["file_count"]:,}</strong></div>
<div class="card"><span>Directories scanned</span><strong>{scan["directory_count"]:,}</strong></div>
<div class="card"><span>File bytes found</span><strong>{format_bytes(scan["total_file_bytes"])}</strong></div>
<div class="card"><span>Access errors</span><strong>{scan["error_count"]:,}</strong></div>
</div>
<h2>Largest files</h2><div class="panel">{bar_list(data["top_files"], "path", "size")}</div>
<h2>Largest folders</h2><div class="panel">{bar_list(data["top_folders"], "path", "size")}</div>
<h2>Largest app folders</h2><div class="panel">{bar_list(data["top_apps"], "name", "size")}</div>
<h2>Storage by category</h2><div class="panel">{bar_list(data["categories"], "name", "size")}</div>
</main></body></html>
"""
    with open(output, "w", encoding="utf-8") as handle:
        handle.write(content)


def run_gui(default_output):
    window = tk.Tk()
    window.title("Drive Storage Analyzer")
    window.geometry("820x620")
    window.minsize(700, 520)
    window.configure(background="#f8fafc")

    style = ttk.Style(window)
    try:
        style.theme_use("vista")
    except tk.TclError:
        pass
    style.configure("TFrame", background="#f8fafc")
    style.configure("Card.TFrame", background="#ffffff", borderwidth=1, relief="solid")
    style.configure("TLabel", background="#f8fafc", foreground="#020617", font=("Segoe UI", 10))
    style.configure("Title.TLabel", background="#f8fafc", foreground="#0f172a", font=("Segoe UI", 20, "bold"))
    style.configure("Section.TLabel", background="#ffffff", foreground="#475569", font=("Segoe UI", 9, "bold"))
    style.configure("Status.TLabel", background="#ffffff", foreground="#334155", font=("Consolas", 9))
    style.configure("TButton", font=("Segoe UI", 10), padding=(12, 8))
    style.configure("Primary.TButton", font=("Segoe UI", 10, "bold"), padding=(16, 10))
    style.configure("TEntry", padding=(8, 7))
    style.configure("Horizontal.TProgressbar", troughcolor="#e8ecf1", background="#0369a1")

    roots = []
    report_path = {"value": None}

    frame = ttk.Frame(window, padding=24)
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text="Drive Storage Analyzer", style="Title.TLabel").pack(anchor="w")
    ttk.Label(
        frame,
        text="Find large files, folders, apps, and storage categories.",
        foreground="#475569",
    ).pack(anchor="w", pady=(2, 18))

    ttk.Label(frame, text="PATHS TO SCAN", style="Section.TLabel").pack(anchor="w")

    list_frame = ttk.Frame(frame)
    list_frame.pack(fill="x", pady=(6, 10))
    root_list = tk.Listbox(
        list_frame,
        height=5,
        activestyle="dotbox",
        borderwidth=1,
        highlightthickness=1,
        highlightbackground="#cbd5e1",
        highlightcolor="#0369a1",
        selectbackground="#dbeafe",
        selectforeground="#0f172a",
        font=("Segoe UI", 10),
    )
    root_list.pack(side="left", fill="x", expand=True)
    scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=root_list.yview)
    scrollbar.pack(side="right", fill="y")
    root_list.configure(yscrollcommand=scrollbar.set)

    controls = ttk.Frame(frame)
    controls.pack(fill="x")

    def add_path():
        path = filedialog.askdirectory(title="Select a folder or drive")
        if not path:
            return
        path = os.path.abspath(path)
        if path not in roots:
            roots.append(path)
            root_list.insert("end", path)

    def remove_path():
        selection = root_list.curselection()
        if not selection:
            return
        index = selection[0]
        root_list.delete(index)
        roots.pop(index)

    add_button = ttk.Button(controls, text="Add Folder or Drive", command=add_path)
    add_button.pack(side="left")
    remove_button = ttk.Button(controls, text="Remove", command=remove_path)
    remove_button.pack(side="left", padx=(8, 0))

    ttk.Label(frame, text="Output folder", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(14, 6))
    output_var = tk.StringVar(value=os.path.abspath(default_output))
    output_row = ttk.Frame(frame)
    output_row.pack(fill="x")
    output_entry = ttk.Entry(output_row, textvariable=output_var)
    output_entry.pack(side="left", fill="x", expand=True)

    def choose_output():
        path = filedialog.askdirectory(title="Select output folder")
        if path:
            output_var.set(os.path.abspath(path))

    browse_button = ttk.Button(output_row, text="Browse", command=choose_output)
    browse_button.pack(side="left", padx=(8, 0))

    progress = ttk.Progressbar(frame, mode="indeterminate", style="Horizontal.TProgressbar")
    progress.pack(fill="x", pady=(14, 8))
    progress.pack_forget()

    status_frame = ttk.Frame(frame, padding=12)
    status_frame.configure(relief="solid", borderwidth=1)
    status_frame.pack(fill="both", expand=True, pady=(6, 10))
    ttk.Label(status_frame, text="STATUS", style="Section.TLabel").pack(anchor="w")
    status = tk.Text(
        status_frame,
        height=7,
        wrap="word",
        borderwidth=0,
        highlightthickness=0,
        background="#ffffff",
        foreground="#334155",
        font=("Consolas", 9),
        padx=0,
        pady=8,
    )
    status.pack(fill="both", expand=True)
    status.insert("1.0", "Ready\nNo files are deleted or moved.\nSelect a folder or drive, then start the scan.")
    status.configure(state="disabled")

    action_row = ttk.Frame(frame)
    action_row.pack(fill="x")

    open_button = ttk.Button(
        action_row,
        text="Open HTML Report",
        command=lambda: webbrowser.open("file://" + report_path["value"]) if report_path["value"] else None,
        state="disabled",
    )
    open_button.pack(side="right")

    def set_status(message):
        status.configure(state="normal")
        status.insert("end", message)
        status.see("end")
        status.configure(state="disabled")

    def scan():
        if not roots:
            messagebox.showwarning("No path selected", "Add at least one folder or drive.")
            return

        scan_button.configure(state="disabled")
        open_button.configure(state="disabled")
        add_button.configure(state="disabled")
        remove_button.configure(state="disabled")
        browse_button.configure(state="disabled")
        output_entry.configure(state="disabled")
        progress.pack(fill="x", pady=(14, 8), before=status_frame)
        progress.start(12)
        status.configure(state="normal")
        status.delete("1.0", "end")
        status.configure(state="disabled")
        set_status("Scanning...\nKeep this window open while the selected paths are analyzed.\n")

        def worker():
            try:
                selected_roots = list(roots)
                output = os.path.abspath(output_var.get())
                os.makedirs(output, exist_ok=True)
                data = scan_roots(selected_roots, excluded_paths=[output])
                json_path = os.path.join(output, "analysis.json")
                csv_path = os.path.join(output, "largest-files.csv")
                html_path = os.path.join(output, "report.html")
                write_json(data, json_path)
                write_csv(data, csv_path)
                write_html(data, html_path)
                report_path["value"] = html_path

                def finish():
                    progress.stop()
                    progress.pack_forget()
                    set_status(
                        f"Scanned {data['scan']['file_count']:,} files in "
                        f"{data['scan']['directory_count']:,} directories.\n"
                        f"Found {format_bytes(data['scan']['total_file_bytes'])}. "
                        f"Errors: {data['scan']['error_count']:,}\n"
                        f"Report: {html_path}\n"
                    )
                    scan_button.configure(state="normal")
                    open_button.configure(state="normal")
                    add_button.configure(state="normal")
                    remove_button.configure(state="normal")
                    browse_button.configure(state="normal")
                    output_entry.configure(state="normal")

                window.after(0, finish)
            except Exception as exc:
                def failed():
                    progress.stop()
                    progress.pack_forget()
                    set_status(f"Scan failed: {exc}\n")
                    scan_button.configure(state="normal")
                    add_button.configure(state="normal")
                    remove_button.configure(state="normal")
                    browse_button.configure(state="normal")
                    output_entry.configure(state="normal")
                window.after(0, failed)

        threading.Thread(target=worker, daemon=True).start()

    scan_button = ttk.Button(action_row, text="Start Read-Only Scan", command=scan, style="Primary.TButton")
    scan_button.pack(side="left")

    window.mainloop()


def main():
    parser = argparse.ArgumentParser(description="Read-only storage scanner. No files are deleted or moved.")
    parser.add_argument("paths", nargs="*", help="Drive letter, folder, or file paths to scan")
    parser.add_argument("-o", "--output", default="drive-analysis", help="Output directory")
    args = parser.parse_args()

    if not args.paths:
        run_gui(args.output)
        return 0

    roots = [os.path.abspath(path) for path in args.paths]
    os.makedirs(args.output, exist_ok=True)
    print(f"Scanning {', '.join(roots)}...")
    data = scan_roots(roots, excluded_paths=[os.path.abspath(args.output)])

    json_path = os.path.join(args.output, "analysis.json")
    csv_path = os.path.join(args.output, "largest-files.csv")
    html_path = os.path.join(args.output, "report.html")
    write_json(data, json_path)
    write_csv(data, csv_path)
    write_html(data, html_path)

    print(f"Scanned {data['scan']['file_count']:,} files in {data['scan']['directory_count']:,} directories.")
    print(f"Found {format_bytes(data['scan']['total_file_bytes'])}.")
    print(f"Errors: {data['scan']['error_count']:,}")
    print(f"Report: {html_path}")
    print(f"Data: {json_path}")
    print(f"CSV: {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
