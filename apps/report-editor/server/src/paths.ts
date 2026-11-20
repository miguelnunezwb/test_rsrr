import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";

const here = path.dirname(fileURLToPath(import.meta.url));

export function findRepoRoot(start = here): string {
  let cur = path.resolve(start);
  while (true) {
    if (
      fs.existsSync(path.join(cur, "setup.py")) ||
      (fs.existsSync(path.join(cur, "src", "rsrs")) &&
        fs.existsSync(path.join(cur, "assets", "prompts", "registry.yml")))
    ) {
      return cur;
    }
    const parent = path.dirname(cur);
    if (parent === cur) {
      throw new Error("Cannot locate repo root from the report editor.");
    }
    cur = parent;
  }
}

export const REPO_ROOT = findRepoRoot();

dotenv.config({ path: path.join(REPO_ROOT, ".env") });
dotenv.config({
  path: path.join(REPO_ROOT, "apps", "report-editor", ".env"),
  override: false,
});

export const ASSETS = path.join(REPO_ROOT, "assets");
export const SPECS_DIR = path.join(ASSETS, "specifications", "sections");
export const PROMPTS_DIR = path.join(ASSETS, "prompts");
export const LOCAL_DATA = path.join(REPO_ROOT, ".local_data");
export const GOLD_ARTIFACTS = path.join(LOCAL_DATA, "gold_artifacts");
export const REPORTING_DIR = path.join(GOLD_ARTIFACTS, "reporting");
export const GOLD_MD = path.join(LOCAL_DATA, "gold", "markdown");
export const EDITOR_DIR = path.join(LOCAL_DATA, "report-editor");
export const SQLITE_PATH = path.join(EDITOR_DIR, "editor.sqlite");
export const EXPORT_DIR = path.join(EDITOR_DIR, "exports");

const STAGE_FILES: Record<string, string> = {
  editing: "edit.json",
  coverage: "coverage.json",
  citations: "citation_registry.json",
  tables: "table.json",
};

export function sectionSpecPath(stem: string): string {
  return path.join(SPECS_DIR, `${stem}.yml`);
}

export function reportingLatestPath(): string {
  return path.join(REPORTING_DIR, "latest.json");
}

export function readReportingRunId(): string {
  const file = reportingLatestPath();
  if (!fs.existsSync(file)) {
    throw new Error(
      `Missing reporting latest.json: ${file}. Run notebook 09, then download the reporting folder.`,
    );
  }
  const raw = JSON.parse(fs.readFileSync(file, "utf8")) as { run_id?: string };
  const runId = String(raw.run_id || "").trim();
  if (!runId) {
    throw new Error(`latest.json is missing run_id: ${file}`);
  }
  return runId;
}

export function reportingSectionDir(
  country: string,
  sectionFs: string,
  runId?: string,
): string {
  const id = runId || readReportingRunId();
  return path.join(REPORTING_DIR, id, country, sectionFs);
}

export function silverRunPath(country: string, sectionFs: string): string {
  return path.join(reportingSectionDir(country, sectionFs), "run.json");
}

export function silverPath(kind: string, country: string, sectionFs: string): string {
  const file = STAGE_FILES[kind];
  if (!file) throw new Error(`Unknown silver kind ${kind}`);
  return path.join(reportingSectionDir(country, sectionFs), file);
}

export function goldMarkdownPath(country: string, sectionFs: string): string {
  return path.join(GOLD_MD, `${country}_${sectionFs}.md`);
}

export function goldCoveragePath(country: string, sectionFs: string): string {
  return path.join(GOLD_MD, `${country}_${sectionFs}_coverage.md`);
}
