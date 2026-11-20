import { build } from "esbuild";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

await build({
  entryPoints: [path.join(root, "server", "src", "index.ts")],
  bundle: true,
  platform: "node",
  format: "esm",
  outfile: path.join(root, "server", "dist", "index.mjs"),
  external: ["pg-native"],
  banner: {
    js: "import { createRequire } from 'module'; const require = createRequire(import.meta.url);",
  },
});
