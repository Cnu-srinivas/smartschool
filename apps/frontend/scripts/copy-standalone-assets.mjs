// `output: "standalone"` does not copy static assets; do it so `npm start`
// (node .next/standalone/server.js) serves them, exactly like the Docker image.
import { cpSync, existsSync } from "node:fs";

if (existsSync(".next/standalone")) {
  cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });
  if (existsSync("public")) cpSync("public", ".next/standalone/public", { recursive: true });
}
