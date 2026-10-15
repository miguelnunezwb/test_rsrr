import fs from "node:fs";
import path from "node:path";
import { parse as parseYaml } from "yaml";
import { PROMPTS_DIR } from "./paths.ts";

type Registry = {
  prompts: Record<
    string,
    { file: string; components?: string[]; status?: string }
  >;
};

let cached: Registry | null = null;

function loadRegistry(): Registry {
  if (cached) return cached;
  const raw = fs.readFileSync(path.join(PROMPTS_DIR, "registry.yml"), "utf8");
  cached = parseYaml(raw) as Registry;
  return cached;
}

export function loadPrompt(promptId: string): string {
  const entry = loadRegistry().prompts[promptId];
  if (!entry) {
    throw new Error(`Unknown prompt id ${promptId}`);
  }
  const parts = [fs.readFileSync(path.join(PROMPTS_DIR, entry.file), "utf8")];
  for (const rel of entry.components || []) {
    parts.push(fs.readFileSync(path.join(PROMPTS_DIR, rel), "utf8"));
  }
  return parts.join("\n\n");
}

export function promptExists(promptId: string): boolean {
  return Boolean(loadRegistry().prompts[promptId]);
}
