import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import path from "node:path";

/** Starts demo.py. It stops everything when its input closes, so also when this program is killed. */
export default async function start() {
  process.env.DEMO_PASSWORD = randomUUID();
  const demo = spawn(
    "uv",
    [
      ...["run", "--project", "apps/api", "python", "demo.py"],
      ...["--reset", "--name", "e2e", "--until-input-ends"],
    ],
    { cwd: path.resolve(__dirname, "../../.."), stdio: ["pipe", "pipe", "inherit"] },
  );
  const ended = new Promise<void>((resolve) => demo.once("close", () => resolve()));
  await new Promise<void>((resolve, reject) => {
    demo.once("error", reject);
    demo.once("close", (code) => reject(new Error(`demo.py ended with exit code ${code}`)));
    demo.stdout.on("data", (text) => String(text).includes("Ready:") && resolve());
  });
  return async () => {
    demo.stdin.end();
    await ended;
  };
}
