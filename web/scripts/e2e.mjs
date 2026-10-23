import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";
const temp = fileURLToPath(
  new URL("../../.runtime/browser-temp/", import.meta.url),
);
mkdirSync(temp, { recursive: true });
const environment = {
  ...process.env,
  TEMP: temp,
  TMP: temp,
  PLAYWRIGHT_BROWSERS_PATH:
    process.env.PLAYWRIGHT_BROWSERS_PATH ||
    (process.platform === "win32"
      ? join(
          process.env.LOCALAPPDATA || join(homedir(), "AppData", "Local"),
          "ms-playwright",
        )
      : join(homedir(), ".cache", "ms-playwright")),
};
delete environment.NO_COLOR;
const result = spawnSync(
  process.execPath,
  [
    fileURLToPath(
      new URL("../node_modules/@playwright/test/cli.js", import.meta.url),
    ),
    "test",
    ...process.argv.slice(2),
  ],
  { stdio: "inherit", env: environment },
);
process.exit(result.status ?? 1);
