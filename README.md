# Drive Storage Analyzer

Drive Storage Analyzer is a lightweight, read-only Windows storage scanner for
local drives, external USB drives, and folders.

It reports:

- The largest files
- The largest folders
- The largest installed application folders
- Storage totals by file category
- Inaccessible paths and scan errors
- JSON and CSV exports
- An interactive HTML report

The app never deletes or moves files.

## Run from source

Requires Python 3.10 or newer.

```powershell
py -3 drive_analyzer.py
```

This opens the graphical interface. A folder or drive can also be scanned from
the command line:

```powershell
py -3 drive_analyzer.py "C:\"
py -3 drive_analyzer.py "D:\" "E:\"
```

## Build the Windows executable

```powershell
py -3 -m pip install pyinstaller
py -3 -m PyInstaller --noconsole --onefile --name DriveAnalyzer drive_analyzer.py
```

The executable is written to `dist\DriveAnalyzer.exe`.

## Tests

```powershell
py -3 -m unittest -v
```

## Output

Each scan creates:

- `report.html` — visual report
- `analysis.json` — complete structured scan data
- `largest-files.csv` — top files
