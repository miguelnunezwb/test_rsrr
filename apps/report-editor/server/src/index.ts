import http from "node:http";
import cors from "cors";
import express from "express";
import { WebSocketServer } from "ws";
import { hocuspocus } from "./collab.ts";
import { maybeImport } from "./import/neReport.ts";
import { chatRouter } from "./routes/chat.ts";
import { reportsRouter } from "./routes/reports.ts";

maybeImport("NE");

const app = express();
app.use(cors());
app.use(express.json({ limit: "4mb" }));
app.use(reportsRouter);
app.use(chatRouter);

const server = http.createServer(app);
const wss = new WebSocketServer({ noServer: true });

server.on("upgrade", (request, socket, head) => {
  const { url } = request;
  if (url && url.startsWith("/collaboration")) {
    wss.handleUpgrade(request, socket, head, (ws) => {
      hocuspocus.handleConnection(ws, request);
    });
    return;
  }
  socket.destroy();
});

const port = Number(process.env.PORT || 8787);
server.listen(port, () => {
  console.log(`Report editor server on http://127.0.0.1:${port}`);
});
