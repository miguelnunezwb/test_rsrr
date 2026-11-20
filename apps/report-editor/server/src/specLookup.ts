import fs from "node:fs";
import path from "node:path";
import { parse as parseYaml, stringify as stringifyYaml } from "yaml";
import { APP_ROOT } from "./paths.ts";

const specCache = new Map<string, Record<string, unknown>>();

export function specsDir(): string {
  const bundled = path.join(APP_ROOT, "specs");
  if (fs.existsSync(bundled)) return bundled;
  return path.resolve(APP_ROOT, "..", "..", "assets", "specifications", "sections");
}

export function loadSectionSpec(stem: string): Record<string, unknown> | null {
  const key = String(stem || "").trim();
  if (!key) return null;
  const cached = specCache.get(key);
  if (cached) return cached;
  const file = path.join(specsDir(), `${key}.yml`);
  if (!fs.existsSync(file)) return null;
  const parsed = parseYaml(fs.readFileSync(file, "utf8"));
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const spec = parsed as Record<string, unknown>;
  specCache.set(key, spec);
  return spec;
}

export function itemSpecYaml(
  spec: Record<string, unknown> | null,
  kind: "paragraph" | "table",
  id: string,
): string {
  if (!spec) return "";
  const wanted = String(id || "").trim();
  if (!wanted) return "";
  const bare = wanted.includes(":") ? wanted.slice(wanted.lastIndexOf(":") + 1) : wanted;
  const listKey = kind === "paragraph" ? "paragraphs" : "tables";
  const subs = Array.isArray(spec.sub_sections) ? spec.sub_sections : [];
  for (const sub of subs) {
    if (!sub || typeof sub !== "object") continue;
    const items = (sub as Record<string, unknown>)[listKey];
    if (!Array.isArray(items)) continue;
    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      const itemId = String((item as { id?: string }).id || "");
      if (itemId === wanted || itemId === bare) {
        return stringifyYaml(item, { lineWidth: 0 }).trimEnd() + "\n";
      }
    }
  }
  return "";
}

export function itemSpecYamlFromStem(
  stem: string,
  kind: "paragraph" | "table",
  id: string,
): string {
  return itemSpecYaml(loadSectionSpec(stem), kind, id);
}
