import fs from "node:fs";
import path from "node:path";
import express from "express";
import { CLIENT_DIST } from "./paths.ts";
import { migrate } from "./pg.ts";
import { chatRouter } from "./routes/chat.ts";
import { commentsRouter } from "./routes/comments.ts";
import { reportsRouter } from "./routes/reports.ts";
import { specsRouter } from "./routes/specs.ts";

await migrate();

const app = express();
app.use(express.json({ limit: "4mb" }));
app.use(reportsRouter);
app.use(chatRouter);
app.use(commentsRouter);
app.use(specsRouter);

if (fs.existsSync(CLIENT_DIST)) {
  app.use(express.static(CLIENT_DIST));
  app.use((req, res, next) => {
    if (req.method !== "GET") {
      next();
      return;
    }
    if (req.path.startsWith("/api") || req.path === "/health") {
      next();
      return;
    }
    res.sendFile(path.join(CLIENT_DIST, "index.html"));
  });
}

const port = Number(
  process.env.DATABRICKS_APP_PORT || process.env.PORT || 8787,
);
app.listen(port, "0.0.0.0", () => {
  console.log(`Report editor server on http://0.0.0.0:${port}`);
});
