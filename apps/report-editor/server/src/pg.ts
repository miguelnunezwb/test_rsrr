import pg from "pg";
import { readSchemaSql, workspaceUrl } from "./paths.ts";

type TokenCache = { token: string; expires: number };

let pool: pg.Pool | null = null;
let tokenCache: TokenCache | null = null;

function workspaceHost(): string {
  return workspaceUrl();
}

async function workspaceToken(): Promise<string> {
  const host = workspaceHost();
  const clientId = process.env.DATABRICKS_CLIENT_ID || "";
  const clientSecret = process.env.DATABRICKS_CLIENT_SECRET || "";
  if (!host || !clientId || !clientSecret) {
    throw new Error("Databricks app credentials are missing.");
  }
  const auth = Buffer.from(`${clientId}:${clientSecret}`).toString("base64");
  const response = await fetch(`${host}/oidc/v1/token`, {
    method: "POST",
    headers: {
      Authorization: `Basic ${auth}`,
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: "grant_type=client_credentials&scope=all-apis",
  });
  if (!response.ok) {
    throw new Error(`Workspace OAuth failed: ${response.status}`);
  }
  const data = (await response.json()) as { access_token: string; expires_in?: number };
  return data.access_token;
}

async function lakebasePassword(): Promise<string> {
  if (process.env.PGPASSWORD) return process.env.PGPASSWORD;
  const now = Date.now();
  if (tokenCache && tokenCache.expires - now > 120_000) {
    return tokenCache.token;
  }
  const host = workspaceHost();
  const endpoint = process.env.LAKEBASE_ENDPOINT || "";
  if (!host || !endpoint) {
    throw new Error("Set DATABASE_URL, PGPASSWORD, or LAKEBASE_ENDPOINT.");
  }
  const oauth = await workspaceToken();
  const response = await fetch(`${host}/api/2.0/postgres/credentials`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${oauth}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ endpoint }),
  });
  if (!response.ok) {
    throw new Error(`Lakebase credential failed: ${response.status}`);
  }
  const data = (await response.json()) as { token: string; expire_time?: string };
  const expires = data.expire_time
    ? new Date(data.expire_time).getTime()
    : now + 50 * 60 * 1000;
  tokenCache = { token: data.token, expires };
  return data.token;
}

export function getPool(): pg.Pool {
  if (pool) return pool;
  const databaseUrl = process.env.DATABASE_URL;
  if (databaseUrl) {
    pool = new pg.Pool({ connectionString: databaseUrl });
    return pool;
  }
  const rawHost = process.env.PGHOST || process.env.LAKEBASE_ENDPOINT || "";
  const host = rawHost.replace(/^https?:\/\//, "").replace(/\/$/, "");
  if (!host) {
    throw new Error(
      "Set DATABASE_URL for local Postgres, or PGHOST plus Lakebase settings.",
    );
  }
  pool = new pg.Pool({
    host,
    port: Number(process.env.PGPORT || 5432),
    database: process.env.PGDATABASE || "databricks_postgres",
    user: process.env.PGUSER || process.env.DATABRICKS_CLIENT_ID,
    ssl: { rejectUnauthorized: false },
    password: lakebasePassword,
  });
  return pool;
}

export async function all<T>(text: string, params: unknown[] = []): Promise<T[]> {
  const result = await getPool().query(text, params);
  return result.rows as T[];
}

export async function one<T>(
  text: string,
  params: unknown[] = [],
): Promise<T | undefined> {
  const rows = await all<T>(text, params);
  return rows[0];
}

export async function exec(text: string, params: unknown[] = []): Promise<void> {
  await getPool().query(text, params);
}

export async function migrate(): Promise<void> {
  const sql = readSchemaSql();
  for (const statement of sql.split(";")) {
    const stmt = statement.trim();
    if (stmt) await exec(stmt);
  }
}
