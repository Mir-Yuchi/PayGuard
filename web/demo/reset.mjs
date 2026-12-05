import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

const root = fileURLToPath(new URL("../../", import.meta.url));
const web = join(root, "web");
const registerDir = await mkdtemp(join(tmpdir(), "payguard-demo-"));
const registerPath = join(registerDir, "company.json");
const workspace = "presentation-" + randomUUID();

const kinta = {
  id: "DEMO-KINTA",
  name: "Kinta Logistics",
  phone: "+60 12 000 0303",
  bank: "Public Bank",
  account: "3190 0021 5566",
  amount_min: 9800,
  amount_max: 14000,
  verified_at: "2026-11-28T10:00:00+08:00",
  verification_source: "supplier reply",
};

async function seed(apiUrl) {
  async function request(path, source) {
    const response = await fetch(apiUrl + path, {
      signal: AbortSignal.timeout(90_000),
      ...(source && {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(source),
      }),
    });
    if (!response.ok) throw new Error(path + " returned HTTP " + response.status);
    return response.json();
  }

  const spec = await request("/openapi.json");
  const inputs = spec.paths["/screen"].post.requestBody.content["application/json"].examples;
  const meranti = inputs.supplier.value;
  const changed = meranti.text.replace(/7841(\.?\s*)$/, "7847$1");
  if (changed === meranti.text) throw new Error("The supplier example no longer ends in 7841.");
  const followUp = changed.replace(/RM4,800 for INV-1048\b/, "RM3,200 for INV-1049");
  if (followUp === changed) throw new Error("The supplier example no longer includes invoice INV-1048 for RM4,800.");

  const cases = [
    {
      name: "Kinta",
      source: {
        channel: "sms",
        sender: kinta.phone,
        text: `Please pay ${kinta.name} RM12,400 for KL-2291 to ${kinta.bank} account ${kinta.account}.`,
      },
      verdict: "ACT",
      amount: 1_240_000,
    },
    { name: "Meranti", source: { ...meranti, text: changed }, verdict: "ASK", amount: 480_000, supplierChallenge: true },
    { name: "Meranti follow-up", source: { ...meranti, text: followUp }, verdict: "ASK", amount: 320_000, supplierChallenge: true },
    { name: "Owner impersonation", source: inputs.owner.value, verdict: "BLOCK", amount: 9_500_000 },
  ];

  for (const item of cases) {
    const review = await request("/requests", item.source);
    if (review.result.verdict !== item.verdict || review.result.amount_sen !== item.amount ||
      (item.supplierChallenge && review.challenge?.role !== "supplier")) {
      throw new Error(item.name + " returned " + (review.result.verdict ?? "no verdict") +
        " or unexpected payment evidence. Inspect the API configuration before retrying.");
    }
    console.log(item.name + " · " + item.verdict);
  }
}

let backend;
let frontend;
let exited;
let stopping = false;
function stop() {
  stopping = true;
  backend?.kill();
}

process.once("SIGINT", stop);
process.once("SIGTERM", stop);
try {
  const register = JSON.parse(await readFile(join(root, "data/company.json"), "utf8"));
  if (register.synthetic !== true) throw new Error("The demo needs a synthetic company register.");
  if (!register.suppliers.some(supplier => supplier.name === kinta.name)) {
    register.suppliers.push(kinta);
    register.payments.push(...[11900, 12150, 12020].map((amount, index) => ({
      supplier_id: kinta.id,
      invoice_no: "DEMO-KL-" + (index + 1),
      amount,
      bank: kinta.bank,
      account: kinta.account,
    })));
  }
  await writeFile(registerPath, JSON.stringify(register));

  const localEnv = existsSync(join(root, ".env")) ? ["--env-file", ".env"] : [];
  if (stopping) throw new Error("Interrupted");
  backend = spawn("uv", ["run", "--locked", ...localEnv, "uvicorn", "payguard.main:app",
    "--host", "127.0.0.1", "--port", "0", "--no-use-colors"], {
    cwd: root,
    env: {
      ...process.env,
      PAYGUARD_DEMO: "1",
      PAYGUARD_WORKSPACE: workspace,
      PAYGUARD_REGISTER: registerPath,
    },
    stdio: ["ignore", "inherit", "pipe"],
  });
  exited = new Promise(resolve => {
    backend.once("exit", resolve);
    backend.once("error", resolve);
  });
  const apiUrl = await new Promise((resolve, reject) => {
    const lines = createInterface({ input: backend.stderr });
    const timer = setTimeout(() => reject(new Error("The demo API took too long to start.")), 60_000);
    lines.on("line", line => {
      console.error(line);
      const bound = line.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
      if (bound) {
        clearTimeout(timer);
        resolve(bound[1]);
      }
    });
    backend.once("error", reject);
    void exited.then(() => {
      clearTimeout(timer);
      reject(new Error("The demo API stopped before it was ready."));
    });
  });

  await seed(apiUrl);
  await rm(registerDir, { recursive: true, force: true });
  frontend = await createServer({
    root: web,
    server: { port: 5174, proxy: { "/api": { target: apiUrl } } },
  });
  await frontend.listen();
  console.log("Fresh demo workspace. Press Ctrl+C to stop it before the next reset.");
  frontend.printUrls();
  const exit = await exited;
  if (!stopping) throw new Error("The demo API stopped (" + exit + ").");
} catch (error) {
  if (!stopping) {
    console.error(error.message);
    process.exitCode = 1;
  }
} finally {
  stop();
  await Promise.all([frontend?.close(), exited]);
  await rm(registerDir, { recursive: true, force: true });
}
