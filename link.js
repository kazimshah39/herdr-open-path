// Herdr desktop app entry point. The old Herdr plugin uses herdr-plugin.toml instead.
import { appHome, exec } from "herdr";

export async function handleLink({ link }) {
  // Remote and missing files have no local path. Leave them to Herdr.
  if (link.kind !== "file" || !link.path) return "pass";
  const script = `${appHome()}/mods/herdr-open-path/open_path.py`;
  const result = await exec("/usr/bin/python3", [script, "--desktop", JSON.stringify(link)]);
  if (result.code !== 0) throw new Error(result.stderr.trim() || "Could not open the link.");
  return "handled";
}
