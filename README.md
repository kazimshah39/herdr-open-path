# Herdr Open Path

[![CI](https://github.com/kazimshah39/herdr-open-path/actions/workflows/ci.yml/badge.svg)](https://github.com/kazimshah39/herdr-open-path/actions/workflows/ci.yml) [![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A macOS add-on for [Herdr](https://herdr.dev), for both the desktop app and the terminal multiplexer. **Click a local link to open it in your editor or Finder:** Cmd-click in the desktop app, Ctrl-click in the multiplexer. Archive links reveal the archive in Finder without extracting it. No picker, no Pi changes, and no changes to your Mac's default apps.

## Install in the desktop app

Requires Herdr desktop 0.1.21 or later and Python 3 at `/usr/bin/python3` (Xcode Command Line Tools). The folder must be named `herdr-open-path`:

```sh
git clone https://github.com/kazimshah39/herdr-open-path.git ~/.config/herdr-app/mods/herdr-open-path
herdr-app check ~/.config/herdr-app/mods/herdr-open-path
```

Herdr's built-in layouts can't use link add-ons. Make your own copy of the layout once:

```sh
herdr-app do layout.clone '{"name":"main","as":"my-layout"}'
```

Herdr adds the mod to your copy. If it doesn't, add `"link_handlers": ["herdr-open-path"]` at the top level of `~/.config/herdr-app/layouts/my-layout.json`. Your copy no longer gets layout updates from Herdr. To go back, choose the original layout in Settings.

**Cmd-click** a link or a plain path such as `src/main.py:42`. Links from SSH machines are left to Herdr. Settings are in `~/.config/herdr-open-path/config.json`, with the same options as [below](#configuration).

## Install in the terminal multiplexer

Requires **Herdr 0.9.0 or later** and Python 3.9+ at `/usr/bin/python3` (included with the Xcode Command Line Tools). Opening files in an editor also requires the Zed or VS Code command-line tool.

```sh
herdr plugin install kazimshah39/herdr-open-path
```

Keep Herdr mouse capture enabled (the default) and use **Ctrl-click**. If mouse capture is disabled, the outer terminal (such as Ghostty) handles links instead and may open the file with its macOS default app. No extra key binding is needed. To install a specific release, pass its tag with `--ref`. Use `herdr plugin update herdr-open-path` to refresh an unpinned GitHub install.

## Use

- **Folder link:** opens directly in Finder.
- **Archive link:** selects the archive in Finder without opening or extracting it. This covers ZIP, TAR, 7z, RAR, and common compressed formats such as `.tar.gz` and `.tar.xz`.
- **Other file link:** opens in Zed by default. Line and column are used when supplied.
- **Relative link:** resolved from the clicked pane's working directory.
- **Plain text isn't a link.** The plugin handles terminal hyperlinks, not plain text. For [Pi](https://pi.dev), install [Pi Clickable Paths](https://github.com/kazimshah39/pi-clickable-paths) to turn paths in finished replies into links, including in reopened sessions. The plugin runs on the Mac hosting Herdr; it does not translate SSH paths.

| Link destination | Result |
| --- | --- |
| `file:///Users/me/project/docs/` | Finder opens the folder |
| `file:///Users/me/Downloads/build.zip` | Finder selects the ZIP without extracting it |
| `file:///Users/me/project/src/main.py#L42:7` | Editor opens at line 42, column 7 |
| `src/main.py:42` | Editor opens at line 42, relative to the clicked pane |
| `/Users/me/project/src/main.py:42-50` | Editor opens at the start of the range |

To try both routes without an agent, run these in a Herdr pane and **Ctrl-click** the labels:

```sh
printf '\033]8;;file:///Applications/\033\\Open Applications\033]8;;\033\\\n'
printf '\033]8;;file:///etc/hosts#L2\033\\Open hosts at line 2\033]8;;\033\\\n'
```

## Configuration

Run `herdr plugin config-dir herdr-open-path` to find the settings folder. Put this in its `config.json`:

```json
{"editor": "vscode"}
```

The next click uses VS Code. Use `"editor": "zed"` to switch back. If the CLI isn't on Herdr's PATH or in the usual macOS install location, add `"editor_path": "/absolute/path/to/code"`. This is an executable path, not a shell command.

If a click fails, check `herdr plugin log list --plugin herdr-open-path`. Disable any other plugin that takes over local file links if it conflicts. To remove a GitHub install, run `herdr plugin uninstall herdr-open-path`.

## Development

```sh
git clone https://github.com/kazimshah39/herdr-open-path.git
cd herdr-open-path
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 tests/integration_herdr.py
```

The integration test uses a separate Herdr server and a fake editor. To try a checkout in your own session, use `herdr plugin link "$PWD"`; remove that local link with `herdr plugin unlink herdr-open-path`. Bug reports and pull requests are welcome. Please leave private paths and transcript content out of reports.

Written from scratch using the [Herdr plugin API](https://github.com/herdrdev/herdr/blob/v0.9.5/docs/preview/website/src/content/docs/plugins.mdx#link-handlers), [Zed CLI](https://zed.dev/docs/reference/cli), and [VS Code CLI](https://code.visualstudio.com/docs/configure/command-line). The [Files and Links](https://github.com/klinter007/herdr-macos-plugins#files-and-links) and [Dog Ear](https://github.com/fgiova/herdr-dog-ear) projects were reviewed in place for Finder routing and editor line jumps. The plugin does not depend on either project.
