import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dest = path.join(root, ".deploy");

function run(command, args) {
  const result = spawnSync(command, args, { cwd: root, stdio: "inherit" });
  if (result.status !== 0) {
    process.exit(result.status || 1);
  }
}

function copyDir(from, to) {
  fs.mkdirSync(to, { recursive: true });
  fs.cpSync(from, to, { recursive: true });
}

run("npm", ["run", "build"]);

fs.rmSync(dest, { recursive: true, force: true });
fs.mkdirSync(path.join(dest, "client"), { recursive: true });
fs.mkdirSync(path.join(dest, "server", "dist"), { recursive: true });
fs.mkdirSync(path.join(dest, "server", "sql"), { recursive: true });

fs.copyFileSync(path.join(root, "app.yaml"), path.join(dest, "app.yaml"));
fs.copyFileSync(
  path.join(root, "server", "dist", "index.mjs"),
  path.join(dest, "server", "dist", "index.mjs"),
);
fs.copyFileSync(
  path.join(root, "server", "sql", "schema.sql"),
  path.join(dest, "server", "sql", "schema.sql"),
);
copyDir(path.join(root, "client", "dist"), path.join(dest, "client", "dist"));
copyDir(path.join(root, "prompts"), path.join(dest, "prompts"));
copyDir(
  path.resolve(root, "..", "..", "assets", "specifications", "sections"),
  path.join(dest, "specs"),
);

const pkg = {
  name: "rsrs-report-editor",
  private: true,
  version: "0.1.0",
  scripts: { start: "node server/dist/index.mjs" },
  engines: { node: ">=20" },
};
fs.writeFileSync(path.join(dest, "package.json"), `${JSON.stringify(pkg, null, 2)}\n`);
fs.writeFileSync(
  path.join(dest, "package-lock.json"),
  `${JSON.stringify(
    {
      name: pkg.name,
      version: pkg.version,
      lockfileVersion: 3,
      requires: true,
      packages: {
        "": { name: pkg.name, version: pkg.version },
      },
    },
    null,
    2,
  )}\n`,
);
fs.writeFileSync(path.join(dest, ".npmrc"), "offline=true\nfund=false\n");
console.log(`Wrote Databricks package to ${dest}`);
