"""Exercise the real Herdr link API without touching the user's server or desktop."""

import json
import os
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def until(predicate, message):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.03)
    raise AssertionError(message)


class HerdrIntegration(unittest.TestCase):
    def test_dispatch_in_fresh_server(self):
        binary = os.environ.get("HERDR_TEST_BIN") or shutil.which("herdr")
        self.assertTrue(binary, "Set HERDR_TEST_BIN to the Herdr executable.")
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="hop-") as directory:
            self.verify(Path(directory).resolve(), binary)

    def verify(self, root, binary):
        sock = root / "api.sock"
        settings = root / "config" / "herdr" / "config.toml"
        settings.parent.mkdir(parents=True)
        settings.write_text("onboarding = false\n[ui]\nmouse_capture = true\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
        env.update(HERDR_SOCKET_PATH=str(sock), HERDR_CONFIG_PATH=str(settings),
                   XDG_CONFIG_HOME=str(root / "config"), XDG_STATE_HOME=str(root / "state"),
                   SHELL="/bin/sh", TERM="xterm-256color")

        def cli(*args):
            run = subprocess.run([binary, *args], cwd=root, env=env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
            self.assertEqual(run.returncode, 0, f"{args}: {run.stdout}")
            return run.stdout.strip()

        def api(method, **params):
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(4)
                connection.connect(str(sock))
                request = {"id": "integration", "method": method, "params": params}
                connection.sendall((json.dumps(request) + "\n").encode())
                with connection.makefile() as response:
                    reply = json.loads(response.readline())
                self.assertIn("result", reply)
                return reply["result"]

        capture = root / "editor.jsonl"
        editor = root / "fake-editor"
        editor.write_text('#!/usr/bin/python3\nimport json, sys\n'
                          f'with open({str(capture)!r}, "a") as out:\n'
                          '    out.write(json.dumps(sys.argv[1:]) + "\\n")\n')
        editor.chmod(0o755)

        with subprocess.Popen([binary, "server"], cwd=root, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
            try:
                until(sock.is_socket, "The isolated Herdr server did not bind its socket.")
                self.assertIn("version", api("ping"))
                public_repo = os.environ.get("HERDR_TEST_REPO")
                if public_repo:
                    ref = os.environ.get("HERDR_TEST_REF")
                    cli("plugin", "install", public_repo, "--yes", *(["--ref", ref] if ref else []))
                else:
                    cli("plugin", "link", str(ROOT))
                config_dir = Path(cli("plugin", "config-dir", "herdr-open-path"))
                self.assertTrue(config_dir.is_relative_to(root), config_dir)
                config = config_dir / "config.json"
                config.write_text(json.dumps({"editor_path": str(editor)}))

                pane_root = root / "workspace"
                pane_root.mkdir()
                workspace = json.loads(cli("workspace", "create", "--cwd", str(pane_root), "--focus"))
                pane = workspace["result"]["root_pane"]["pane_id"]
                absolute = pane_root / "with space.py"
                absolute.touch()
                relative = pane_root / "src" / "app.py"
                relative.parent.mkdir()
                relative.touch()
                urls = [absolute.as_uri() + "#L12:4", "src/app.py:7:3", "README.md:5", "https://example.com"]
                readme = pane_root / "README.md"
                readme.touch()
                emit = root / "emit.sh"
                rows = ["printf '\\033[2J\\033[H'"]
                for url in urls[:3]:
                    rows.append("printf '\\033]8;;%s\\033\\\\Link\\033]8;;\\033\\\\\\n' " + shlex.quote(url))
                rows += ["printf '%s\\n' https://example.com", "printf '%s\\n' src/app.py:7",
                         "printf '%s\\n' OPEN_PATH_READY", "/bin/sleep 30"]
                emit.write_text("\n".join(rows) + "\n")
                cli("pane", "run", pane, "/bin/sh", str(emit))
                cli("pane", "wait-output", pane, "--match", "OPEN_PATH_READY", "--timeout", "4000")

                def activate(row, expected, handled):
                    result = api("pane.link.activate", pane_id=pane, viewport_row=row, col=2)
                    self.assertEqual((result.get("url"), result["handled"]), (expected, handled), result)

                for row, url in enumerate(urls + [None]):
                    activate(row, url, row < 3)

                def calls():
                    return [json.loads(line) for line in capture.read_text().splitlines()] if capture.exists() else []

                until(lambda: len(calls()) >= 3, f"Editor did not receive three paths: {capture}")
                self.assertCountEqual(calls(), [[f"{absolute}:12:4"], [f"{relative}:7:3"], [f"{readme}:5"]])

                config.write_text(json.dumps({"editor": "vscode", "editor_path": str(editor)}))
                activate(1, urls[1], True)
                until(lambda: len(calls()) >= 4, "VS Code invocation did not arrive.")
                self.assertEqual(calls()[3], ["--goto", f"{relative}:7:3"])
            finally:
                if server.poll() is None:
                    try:
                        api("server.stop")
                        server.wait(timeout=4)
                    except (OSError, subprocess.TimeoutExpired):
                        server.terminate()
                        try:
                            server.wait(timeout=4)
                        except subprocess.TimeoutExpired:
                            server.kill()
                            server.wait(timeout=4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
