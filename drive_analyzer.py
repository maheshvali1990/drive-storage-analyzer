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
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#f5f7fb;color:#172033}}
main{{max-width:1200px;margin:auto;padding:24px}}h1{{margin-bottom:4px}}h2{{margin-top:32px}}
.meta{{color:#61708a}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:20px 0}}
.card{{background:white;border:1px solid #e1e6ef;border-radius:10px;padding:16px}}.card strong{{display:block;font-size:24px}}
.row{{display:grid;grid-template-columns:minmax(180px,35%) 1fr 100px;align-items:center;gap:10px;margin:7px 0}}
.label{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}.track{{background:#e8edf5;height:12px;border-radius:6px}}
.bar{{height:12px;background:#2f71d4;border-radius:6px}}.size{{text-align:right;font-variant-numeric:tabular-nums}}
.note{{background:#fff7df;border-left:4px solid #e0a400;padding:12px;border-radius:4px}}
@media(max-width:700px){{.row{{grid-template-columns:minmax(120px,45%) 1fr 75px}}}}
</style></head><body><main>
<h1>{title}</h1><p class="meta">Generated {html.escape(scan["started_at"])} | Read-only scan</p>
<div class="note">This report does not delete or move files. Review it before taking any cleanup action.</div>
<div class="cards">
<div class="card">Files scanned<strong>{scan["file_count"]:,}</strong></div>
<div class="card">Directories scanned<strong>{scan["directory_count"]:,}</strong></div>
<div class="card">File bytes found<strong>{format_bytes(scan["total_file_bytes"])}</strong></div>
<div class="card">Access errors<strong>{scan["error_count"]:,}</strong></div>
</div>
<h2>Largest files</h2>{bar_list(data["top_files"], "path", "size")}
<h2>Largest folders</h2>{bar_list(data["top_folders"], "path", "size")}
<h2>Largest app folders</h2>{bar_list(data["top_apps"], "name", "size")}
<h2>Storage by category</h2>{bar_list(data["categories"], "name", "size")}
</main></body></html>
"""
    with open(output, "w", encoding="utf-8") as handle:
        handle.write(content)


def run_gui(default_output):
    window = tk.Tk()
    window.title("Drive Storage Analyzer")
    window.geometry("760x520")
    window.minsize(620, 420)

    roots = []
    report_path = {"value": None}

    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text="Paths to scan", font=("Segoe UI", 10, "bold")).pack(anchor="w")

    list_frame = ttk.Frame(frame)
    list_frame.pack(fill="x", pady=(6, 10))
    root_list = tk.Listbox(list_frame, height=5)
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

    ttk.Button(controls, text="Add Folder or Drive", command=add_path).pack(side="left")
    ttk.Button(controls, text="Remove", command=remove_path).pack(side="left", padx=(8, 0))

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

    ttk.Button(output_row, text="Browse", command=choose_output).pack(side="left", padx=(8, 0))

    status = tk.Text(frame, height=10, wrap="word")
    status.pack(fill="both", expand=True, pady=(14, 10))
    status.insert("1.0", "No files are deleted or moved.\nSelect a folder or drive, then start the scan.")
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
        status.configure(state="normal")
        status.delete("1.0", "end")
        status.configure(state="disabled")
        set_status("Scanning...\n")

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
                    set_status(
                        f"Scanned {data['scan']['file_count']:,} files in "
                        f"{data['scan']['directory_count']:,} directories.\n"
                        f"Found {format_bytes(data['scan']['total_file_bytes'])}. "
                        f"Errors: {data['scan']['error_count']:,}\n"
                        f"Report: {html_path}\n"
                    )
                    scan_button.configure(state="normal")
                    open_button.configure(state="normal")

                window.after(0, finish)
            except Exception as exc:
                def failed():
                    set_status(f"Scan failed: {exc}\n")
                    scan_button.configure(state="normal")
                window.after(0, failed)

        threading.Thread(target=worker, daemon=True).start()

    scan_button = ttk.Button(action_row, text="Start Read-Only Scan", command=scan)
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
