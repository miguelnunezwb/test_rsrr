import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";

const here = path.dirname(fileURLToPath(import.meta.url));

export const APP_ROOT = path.resolve(here, "..", "..");
export const PROMPTS_DIR = path.join(APP_ROOT, "prompts");
export const SCHEMA_SQL_PATH = path.join(APP_ROOT, "server", "sql", "schema.sql");
export const CLIENT_DIST = path.join(APP_ROOT, "client", "dist");

const repoEnv = path.resolve(APP_ROOT, "..", "..", ".env");
dotenv.config({ path: repoEnv });
dotenv.config({ path: path.join(APP_ROOT, ".env"), override: true });

export function readSchemaSql(): string {
  return fs.readFileSync(SCHEMA_SQL_PATH, "utf8");
}

export function workspaceUrl(): string {
  let host = (
    process.env.DATABRICKS_HOST ||
    process.env.DATABRICKS_WORKSPACE_URL ||
    ""
  ).trim();
  host = host.replace(/\/$/, "");
  if (!host) return "";
  if (!/^https?:\/\//i.test(host)) host = `https://${host}`;
  return host;
}
