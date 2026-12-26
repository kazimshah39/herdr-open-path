"""Open a local hyperlink received from Herdr. No shell or third-party packages."""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit


class OpenPathError(Exception):
    pass


@dataclass(frozen=True)
class Target:
    path: Path
    line: int = 0
    column: int = 0


CONTROL = re.compile(r"[\x00-\x1f\x7f]")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
NUMBER = r"([1-9][0-9]{0,8})"
COLON_POSITION = re.compile(rf":{NUMBER}(?::{NUMBER}|-{NUMBER})?$")
HASH_POSITION = re.compile(rf"L{NUMBER}(?::{NUMBER}|-L?{NUMBER}|C{NUMBER})?", re.I)
BAD_ESCAPE = re.compile(r"%(?![0-9a-f]{2})", re.I)
ENCODED_SEPARATOR = re.compile(r"%2f|%5c", re.I)
ARCHIVE_SUFFIXES = frozenset({
    ".zip", ".zipx", ".tar", ".tgz", ".tbz", ".tbz2", ".txz", ".tzst",
    ".gz", ".bz2", ".xz", ".zst", ".7z", ".rar",
})
EDITOR_FALLBACKS = {
    "zed": ("zed", "/usr/local/bin/zed", "/Applications/Zed.app/Contents/MacOS/cli"),
    "vscode": ("code", "/usr/local/bin/code", "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"),
}


def decode_path(path):
    if BAD_ESCAPE.search(path) or ENCODED_SEPARATOR.search(path):
        raise OpenPathError("Invalid escape in the local path.")
    try:
        return unquote(path, errors="strict")
    except UnicodeError as exc:
        raise OpenPathError("The local path is not valid UTF-8.") from exc


def local_path(path, cwd):
    if not path or CONTROL.search(path) or "\\" in path or path.startswith("//"):
        raise OpenPathError("Not a valid local path.")
    if path.startswith("~/"):
        return Path.home() / path[2:].lstrip("/")
    if path.startswith("~"):
        raise OpenPathError("Only the current user's home directory is supported.")
    if path.startswith("/"):
        return Path(path)
    if SCHEME.match(path):
        raise OpenPathError("Only local filesystem links are supported.")
    if not isinstance(cwd, str) or not Path(cwd).is_absolute() or CONTROL.search(cwd):
        raise OpenPathError("Herdr did not provide a working directory for this relative link.")
    return Path(cwd) / path


def existing(path):
    return path.is_dir() or path.is_file()


def split_position(path, fragment):
    line = column = 0
    suffix = COLON_POSITION.search(path)
    if suffix:
        path = path[:suffix.start()]
        line = int(suffix[1])
        column = int(suffix[2] or 0)
    position = HASH_POSITION.fullmatch(fragment)
    if position:
        line = int(position[1])
        column = int(position[2] or position[4] or 0)
    return path, line, column


def resolve_target(link, cwd=None):
    if not link or CONTROL.search(link) or link.startswith(" "):
        raise OpenPathError("No valid local link was provided by Herdr.")
    is_url = link.lower().startswith("file://")
    if is_url:
        try:
            uri = urlsplit(link)
        except ValueError as exc:
            raise OpenPathError("Invalid file URL.") from exc
        if uri.netloc.lower() not in ("", "localhost") or not uri.path.startswith("/"):
            raise OpenPathError("Only file URLs on this Mac are supported.")
        if "?" in link.split("#", 1)[0]:
            raise OpenPathError("Query strings are not supported on file URLs.")
        raw_path, fragment = uri.path, uri.fragment
    else:
        # Pi also emits OSC 8 destinations such as src/main.py:42 or /tmp/report.md.
        # Prefer a literal existing name over interpreting its punctuation as metadata.
        # A filename like README.md:42 resembles a scheme only until the suffix is removed.
        base, _, _ = split_position(link.partition("#")[0], "")
        if SCHEME.match(base) or link.startswith(("#", "?", "//")):
            raise OpenPathError("Only local filesystem links are supported.")
        if not SCHEME.match(link):
            literal = local_path(link, cwd)
            if existing(literal):
                return Target(literal.resolve())
        raw_path, _, fragment = link.partition("#")
        if "?" in raw_path:
            raise OpenPathError("Query strings are not supported on local links.")

    # A colon or hash encoded as part of a filename is not a line marker.
    # Prefer the exact file if it exists, even when its name ends with :42.
    whole = decode_path(raw_path)
    if not SCHEME.match(whole):
        literal = local_path(whole, cwd)
        if existing(literal):
            _, line, column = split_position("", fragment)
            return Target(literal.resolve(), line, column)
    raw_path, line, column = split_position(raw_path, fragment)
    path = local_path(decode_path(raw_path), cwd)
    if not existing(path):
        raise OpenPathError("The linked file or folder does not exist from this pane.")
    return Target(path.resolve(), line, column)


def config_from(directory):
    if not directory:
        return {}
    config = Path(directory) / "config.json"
    try:
        content = json.loads(config.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise OpenPathError(f"Cannot read {config}: {exc}") from exc
    if not isinstance(content, dict) or set(content) - {"editor", "editor_path"}:
        raise OpenPathError(f"Use only 'editor' and optional 'editor_path' in {config}.")
    return content


def finder_args(path):
    if path.is_dir():
        return ["/usr/bin/open", "-a", "Finder", str(path)]
    if path.suffix.lower() in ARCHIVE_SUFFIXES:
        return ["/usr/bin/open", "-R", str(path)]
    return None


def editor_args(target, config):
    editor = config.get("editor", "zed")
    if not isinstance(editor, str) or editor not in EDITOR_FALLBACKS:
        raise OpenPathError("Set 'editor' to 'zed' or 'vscode' in config.json.")
    candidates = EDITOR_FALLBACKS[editor]
    if "editor_path" in config:
        custom = config["editor_path"]
        if not isinstance(custom, str) or not Path(custom).is_absolute() or CONTROL.search(custom):
            raise OpenPathError("Set 'editor_path' to an absolute editor CLI path in config.json.")
        candidates = (custom,)
    command = next((path for name in candidates if (path := shutil.which(name))), None)
    if not command:
        raise OpenPathError(f"Cannot find the {editor} CLI. Install it or set 'editor_path' in config.json.")

    arg = str(target.path)
    if target.line:
        arg += f":{target.line}"
        if target.column:
            arg += f":{target.column}"
    return [command, "--goto", arg] if editor == "vscode" and target.line else [command, arg]


def desktop_target(link):
    """The desktop app has already checked the path; file URLs still need their line."""
    if not isinstance(link, dict) or not isinstance(link.get("path"), str):
        raise OpenPathError("Herdr did not provide a local path.")
    path = Path(link["path"])
    if not path.is_absolute() or not existing(path):
        raise OpenPathError("The linked file or folder does not exist.")
    raw = link.get("raw")
    if isinstance(raw, str) and raw.lower().startswith("file:"):
        try:
            return resolve_target(raw)
        except OpenPathError:
            pass
    return Target(path.resolve(), int(link.get("line") or 0), int(link.get("column") or 0))


def request(args):
    """Return the target and settings folder for the Herdr version that called us."""
    if args[:1] == ["--desktop"] and len(args) == 2:
        return desktop_target(json.loads(args[1])), Path.home() / ".config" / "herdr-open-path"
    context = json.loads(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "{}"))
    if not isinstance(context, dict):
        raise OpenPathError("Invalid Herdr pane context.")
    target = resolve_target(os.environ.get("HERDR_PLUGIN_CLICKED_URL", ""), context.get("focused_pane_cwd"))
    return target, os.environ.get("HERDR_PLUGIN_CONFIG_DIR")


def main(args=()):
    try:
        target, config = request(list(args))
        command = finder_args(target.path)
        if command is None:
            command = editor_args(target, config_from(config))
        subprocess.run(command, check=True)
    except (OpenPathError, OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Herdr Open Path: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
