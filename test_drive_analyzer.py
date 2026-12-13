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


if __name__ == "__main__":
    unittest.main()
