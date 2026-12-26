import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from open_path import OpenPathError, Target, config_from, desktop_target, editor_args, finder_args, main, resolve_target


class OpenPathTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.file = self.root / "src" / "café and notes.py"
        self.file.parent.mkdir()
        self.file.touch()
        self.plain = self.root / "README.md"
        self.plain.touch()
        self.cwd = str(self.root)

    def test_file_url_position(self):
        for suffix in ("#L42:7", "#L42C7", ":42:7"):
            with self.subTest(suffix=suffix):
                self.assertEqual(resolve_target(self.file.as_uri() + suffix), Target(self.file, 42, 7))

    def test_line_ranges_use_start(self):
        for link in ("README.md:42-50", self.plain.as_uri() + "#L42-L50"):
            self.assertEqual(resolve_target(link, self.cwd), Target(self.plain, 42))

    def test_relative_and_absolute_markdown_destinations(self):
        for link in ("src/caf%C3%A9%20and%20notes.py:42", str(self.file) + ":42", "./src/café and notes.py:42"):
            with self.subTest(link=link):
                self.assertEqual(resolve_target(link, self.cwd), Target(self.file, 42))
        self.assertEqual(resolve_target("README.md", self.cwd), Target(self.plain))

    def test_literal_colon_in_file_name(self):
        path = self.root / "notes % ready.txt:42"
        path.touch()
        self.assertEqual(resolve_target(str(path)), Target(path))
        self.assertEqual(resolve_target(path.as_uri()), Target(path))

    def test_folder_command_does_not_need_an_editor(self):
        folder = self.root / "folder.zip"
        folder.mkdir()
        target = resolve_target(folder.as_uri() + "/")
        self.assertEqual(finder_args(target.path), ["/usr/bin/open", "-a", "Finder", str(folder)])

    def test_archive_names_route_to_finder_reveal(self):
        for name in ("WorkPier build.ZIP", "build.tar.gz", "bundle.7z", "bundle.rar"):
            with self.subTest(name=name):
                archive = self.root / name
                archive.touch()
                target = resolve_target(archive.as_uri())
                self.assertEqual(finder_args(target.path), ["/usr/bin/open", "-R", str(archive)])
        ordinary = self.root / "archive.zip.md"
        ordinary.touch()
        self.assertIsNone(finder_args(ordinary))

    def test_archive_click_is_independent_of_editor_config(self):
        archive = self.root / "archive.zip"
        archive.touch()
        (self.root / "config.json").write_text("not valid JSON")
        env = {"HERDR_PLUGIN_CLICKED_URL": archive.as_uri() + "#L12:4",
               "HERDR_PLUGIN_CONFIG_DIR": self.cwd}
        with patch.dict(os.environ, env, clear=True), patch("open_path.subprocess.run") as run:
            self.assertEqual(main(), 0)
            run.assert_called_once_with(["/usr/bin/open", "-R", str(archive)], check=True)

    def test_invalid_and_nonlocal_targets_rejected(self):
        for link in ("https://example.com/README.md", "file://another-mac/etc/hosts", "//server/share",
                     "file:///tmp/%00", "file:///tmp/%2fREADME.md", "file:///tmp/%GG",
                     self.plain.as_uri() + "?arg=1", "missing.sh", "src/café and notes.py\n"):
            with self.subTest(link=link), self.assertRaises(OpenPathError):
                resolve_target(link, self.cwd)
        with self.assertRaisesRegex(OpenPathError, "working directory"):
            resolve_target("README.md")

    def test_localhost_file_url_supported(self):
        self.assertEqual(resolve_target(self.plain.as_uri().replace("file://", "file://localhost", 1)), Target(self.plain))

    def test_editor_arguments_are_separate(self):
        target = Target(self.file, 42, 7)
        with patch("open_path.shutil.which", side_effect=lambda name: f"/fake/{name}"):
            self.assertEqual(editor_args(target, {}), ["/fake/zed", f"{self.file}:42:7"])
            self.assertEqual(editor_args(target, {"editor": "vscode"}), ["/fake/code", "--goto", f"{self.file}:42:7"])
            self.assertEqual(editor_args(Target(self.file), {"editor": "vscode"}), ["/fake/code", str(self.file)])

    def test_config_and_missing_editor(self):
        self.assertEqual(config_from(self.root), {})
        (self.root / "config.json").write_text('{"editor":"vscode","editor_path":"/Applications/My Code"}')
        config = config_from(self.root)
        with patch("open_path.shutil.which", return_value=None) as which:
            with self.assertRaisesRegex(OpenPathError, "Cannot find the vscode CLI"):
                editor_args(Target(self.file), config)
            which.assert_called_once_with("/Applications/My Code")

    def test_herdr_invocation_uses_clicked_pane(self):
        env = {"HERDR_PLUGIN_CLICKED_URL": "README.md:17:2",
               "HERDR_PLUGIN_CONTEXT_JSON": json.dumps({"focused_pane_cwd": self.cwd})}
        with patch.dict(os.environ, env, clear=True), patch("open_path.shutil.which", return_value="/fake/zed"), patch("open_path.subprocess.run") as run:
            self.assertEqual(main(), 0)
            run.assert_called_once_with(["/fake/zed", f"{self.plain}:17:2"], check=True)

    def test_desktop_links(self):
        path = str(self.file)
        cases = (
            ({"raw": "src/x.py:42:7.", "path": path, "line": 42, "column": 7}, Target(self.file, 42, 7)),
            ({"raw": self.file.as_uri() + "#L42:7", "path": path}, Target(self.file, 42, 7)),
            ({"raw": self.file.as_uri() + "?plain=1", "path": path}, Target(self.file)),
            ({"raw": str(self.root), "path": str(self.root)}, Target(self.root)),
        )
        for link, target in cases:
            with self.subTest(raw=link["raw"]):
                self.assertEqual(desktop_target(link), target)
        for link in (None, {"raw": "x", "path": None}, {"raw": "x", "path": str(self.root / "missing")}):
            with self.subTest(link=link), self.assertRaises(OpenPathError):
                desktop_target(link)

    def test_desktop_archive_revealed(self):
        archive = self.root / "build.tar.gz"
        archive.touch()
        with patch("open_path.subprocess.run") as run:
            self.assertEqual(main(["--desktop", json.dumps({"raw": str(archive), "path": str(archive)})]), 0)
            run.assert_called_once_with(["/usr/bin/open", "-R", str(archive)], check=True)


if __name__ == "__main__":
    unittest.main()
