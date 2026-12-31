import { existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { delimiter, join } from "node:path";

import { type Host, localHost, which } from "./connect.js";
import { directory } from "./credentials.js";
import type { Console } from "./ui.js";
import { VERSION } from "./version.js";

export const PACKAGE = "@alexein/cli";

export function installed(host: Host): boolean {
  return lasting(host) !== undefined;
}

function lasting(host: Host): string | undefined {
  const dirs = (host.env.PATH ?? "")
    .split(delimiter)
    .filter(
      (dir) =>
        dir && !/[\\/]node_modules[\\/]\.bin[\\/]?$/.test(dir) && !/[\\/]_npx[\\/]/.test(dir),
    );
  return which("alexein", { ...host.env, PATH: dirs.join(delimiter) }, host.platform);
}

const numbers = (version: string) => version.split(".").map((n) => Number.parseInt(n, 10) || 0);

export function older(a: string, b: string): boolean {
  const [x, y] = [numbers(a), numbers(b)];
  for (let i = 0; i < Math.max(x.length, y.length); i++)
    if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) < (y[i] ?? 0);
  return false;
}

export function staleNote(
  host: Host,
  self: string | undefined = process.argv[1],
): string | undefined {
  const path = lasting(host);
  if (!path) return undefined;
  const real = (file: string) => {
    try {
      return realpathSync(file);
    } catch {
      return file;
    }
  };
  if (self && real(path) === real(self)) return undefined;
  const said = /@alexein\/cli v?(\d+(?:\.\d+)*)/.exec(host.run(path, ["--version"]).out);
  if (!said || !older(said[1]!, VERSION)) return undefined;
  return `The alexein command installed here is ${said[1]}, older than this ${VERSION}: npm update -g ${PACKAGE}`;
}

function npmBin(host: Host): string | undefined {
  const done = host.run("npm", ["prefix", "-g"]);
  const prefix = done.code === 0 ? done.out.trim().split("\n").at(-1)?.trim() : undefined;
  if (!prefix) return undefined;
  return host.platform === "win32" ? prefix : join(prefix, "bin");
}

export function install(console: Console, host: Host = localHost()): number {
  if (installed(host)) {
    console.line("alexein is on your PATH already: type alexein in any terminal.");
    console.line(`  To upgrade it: npm update -g ${PACKAGE}`);
    return 0;
  }
  if (!host.has("npm")) {
    console.fail("npm is not on PATH: install Node 20 or newer, then run this again");
    return 1;
  }
  console.step("running", `npm install -g ${PACKAGE}`);
  if (host.attach("npm", ["install", "-g", PACKAGE]) !== 0) {
    console.fail(
      `npm install -g ${PACKAGE} failed. Where npm's global folder needs an administrator, ` +
        "run it with sudo, or set npm's prefix to a folder you own.",
    );
    return 1;
  }
  if (installed(host)) {
    console.step("installed", "alexein: type alexein in any terminal");
    return 0;
  }
  const bin = npmBin(host);
  console.step("installed", `alexein, in ${bin ?? "npm's global folder"}`);
  console.line(
    "  That folder is not on your PATH. Add it in your shell's profile, then open a new terminal:",
  );
  console.line(`    export PATH="${bin ?? "$(npm prefix -g)/bin"}:$PATH"`);
  return 0;
}

const stateFile = (host: Host) => join(directory(host), "state.json");

function declined(host: Host): boolean {
  try {
    return JSON.parse(readFileSync(stateFile(host), "utf8")).install === "declined";
  } catch {
    return false;
  }
}

function decline(host: Host): void {
  const path = stateFile(host);
  let state: Record<string, unknown> = {};
  try {
    if (existsSync(path)) state = JSON.parse(readFileSync(path, "utf8"));
  } catch {
    state = {};
  }
  mkdirSync(directory(host), { recursive: true, mode: 0o700 });
  writeFileSync(path, JSON.stringify({ ...state, install: "declined" }, null, 2) + "\n");
}

export function noteStale(
  console: Console,
  host: Host = localHost(),
  terminal: boolean = Boolean(process.stdout.isTTY),
): void {
  const stale = terminal ? staleNote(host) : undefined;
  if (!stale) return;
  console.line();
  console.line(`  ${stale}`);
}

export async function offerInstall(
  console: Console,
  host: Host = localHost(),
  terminal: boolean = Boolean(process.stdout.isTTY),
): Promise<void> {
  if (!terminal) return;
  noteStale(console, host, terminal);
  if (!console.interactive || installed(host) || declined(host)) return;
  console.line();
  if (
    await console.confirm(
      "Install the alexein command, so you can type alexein in any terminal?",
      true,
    )
  ) {
    install(console, host);
    return;
  }
  decline(host);
  console.line(`  Not installed, and not asked again. Any time: npx ${PACKAGE} install`);
}
