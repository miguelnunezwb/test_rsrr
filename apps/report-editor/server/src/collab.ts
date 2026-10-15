import { Database } from "@hocuspocus/extension-database";
import { Server } from "@hocuspocus/server";
import { db } from "./db.ts";

export const hocuspocus = Server.configure({
  name: "rsrs-report-editor",
  timeout: 30000,
  extensions: [
    new Database({
      fetch: async ({ documentName }) => {
        const row = db
          .prepare(`SELECT state FROM yjs_documents WHERE name = ?`)
          .get(documentName) as { state: Buffer } | undefined;
        return row?.state ?? null;
      },
      store: async ({ documentName, state }) => {
        const now = new Date().toISOString();
        db.prepare(
          `INSERT INTO yjs_documents (name, state, updated_at)
           VALUES (?, ?, ?)
           ON CONFLICT(name) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at`,
        ).run(documentName, Buffer.from(state), now);
      },
    }),
  ],
});
