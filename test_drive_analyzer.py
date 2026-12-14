import os
import tempfile
import unittest

import drive_analyzer


class DriveAnalyzerTests(unittest.TestCase):
    def test_scan_and_reports(self):
        with tempfile.TemporaryDirectory() as root:
            nested = os.path.join(root, "nested")
            os.mkdir(nested)
            with open(os.path.join(root, "large.bin"), "wb") as handle:
                handle.write(b"x" * 4096)
            with open(os.path.join(nested, "small.txt"), "wb") as handle:
                handle.write(b"small")

            data = drive_analyzer.scan_roots([root])

            self.assertEqual(data["scan"]["file_count"], 2)
            self.assertEqual(data["scan"]["total_file_bytes"], 4101)
            self.assertEqual(data["top_files"][0]["path"], os.path.join(root, "large.bin"))
            self.assertTrue(any(item["name"] == "Documents" for item in data["categories"]))

            drive_analyzer.write_json(data, os.path.join(root, "analysis.json"))
            drive_analyzer.write_csv(data, os.path.join(root, "files.csv"))
            drive_analyzer.write_html(data, os.path.join(root, "report.html"))
            self.assertTrue(os.path.exists(os.path.join(root, "report.html")))

    def test_app_lookup_excludes_cache_folders(self):
        program_root = os.path.join(tempfile.gettempdir(), "Program Files")
        self.assertEqual(
            drive_analyzer.app_name_for(os.path.join(tempfile.gettempdir(), "Cache", "item.bin"), {program_root}),
            "Unknown",
        )

    def test_overlapping_roots_count_files_once(self):
        with tempfile.TemporaryDirectory() as root:
            nested = os.path.join(root, "nested")
            os.mkdir(nested)
            with open(os.path.join(nested, "data.bin"), "wb") as handle:
                handle.write(b"x" * 100)

            data = drive_analyzer.scan_roots([root, nested])

            self.assertEqual(data["scan"]["file_count"], 1)
            self.assertEqual(data["scan"]["total_file_bytes"], 100)

    def test_selected_program_files_root_names_app_folders(self):
        with tempfile.TemporaryDirectory() as root:
            program_files = os.path.join(root, "Program Files")
            app_folder = os.path.join(program_files, "Example App")
            os.makedirs(app_folder)
            with open(os.path.join(app_folder, "app.bin"), "wb") as handle:
                handle.write(b"x" * 100)

            data = drive_analyzer.scan_roots([program_files])

            self.assertEqual(data["top_apps"][0], {"name": "Example App", "size": 100})

    def test_output_directory_is_excluded(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "source.bin"), "wb") as handle:
                handle.write(b"x" * 100)
            output = os.path.join(root, "output")
            os.mkdir(output)
            with open(os.path.join(output, "report.html"), "w", encoding="utf-8") as handle:
                handle.write("old report")

            data = drive_analyzer.scan_roots([root], excluded_paths=[output])

            self.assertEqual(data["scan"]["file_count"], 1)
            self.assertEqual(data["scan"]["total_file_bytes"], 100)

    def test_single_file_updates_folder_totals(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "single.bin")
            with open(source, "wb") as handle:
                handle.write(b"x" * 100)

            data = drive_analyzer.scan_roots([source])

            self.assertEqual(data["scan"]["file_count"], 1)
            self.assertEqual(data["top_files"][0]["path"], source)
            self.assertEqual(data["top_folders"][0], {"path": root, "size": 100})


if __name__ == "__main__":
    unittest.main()
