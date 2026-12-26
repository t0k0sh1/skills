#!/usr/bin/env node
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const LIMIT_MS = Number(process.env.CODEX_REVIEW_LIMIT_MS) || 540_000;
const CLEANUP_MS = 10_000;

function fail(code, message) {
  console.error(message);
  process.exit(code);
}

function findCompanion(plugins) {
  try {
    const installed = JSON.parse(fs.readFileSync(path.join(plugins, "installed_plugins.json"), "utf8"));
    const companion = path.join(
      installed.plugins["codex@openai-codex"][0].installPath,
      "scripts/codex-companion.mjs"
    );
    return fs.existsSync(companion) ? companion : null;
  } catch {
    return null;
  }
}

const [base, questionFile, ...extra] = process.argv.slice(2);
if (!base || !questionFile || extra.length > 0) {
  fail(2, "usage: ask_codex.mjs <base-ref> <question-file>");
}
const question = fs.existsSync(questionFile) ? fs.readFileSync(questionFile, "utf8").trim() : "";
if (!question) {
  fail(2, `no question in ${questionFile}`);
}

const plugins = path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), ".claude"), "plugins");
const companion = findCompanion(plugins);
if (!companion) {
  fail(3, "unavailable: the codex@openai-codex plugin is not installed");
}

const env = { ...process.env, CLAUDE_PLUGIN_DATA: path.join(plugins, "data/codex-openai-codex") };
const review = spawn(
  process.execPath,
  [companion, "adversarial-review", "--base", base, "--", question],
  { env, stdio: ["ignore", "inherit", "inherit"] }
);

function interruptTurn() {
  const options = { env, encoding: "utf8", timeout: CLEANUP_MS };
  const status = spawnSync(process.execPath, [companion, "status", "--json"], options);
  try {
    const job = JSON.parse(status.stdout).running.find(({ pid }) => pid === review.pid);
    return spawnSync(process.execPath, [companion, "cancel", job.id], options).status === 0;
  } catch {
    return false;
  }
}

function stop(reason) {
  const interrupted = interruptTurn();
  review.kill("SIGKILL");
  fail(4, `${reason}; ${interrupted ? "the review was cancelled" : "the review could not be cancelled and may still be running in Codex"}`);
}

setTimeout(() => stop(`no result after ${LIMIT_MS / 1000} seconds`), LIMIT_MS);
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => stop(`stopped by ${signal}`));
}
review.on("error", (error) => fail(1, error.message));
review.on("exit", (code) => process.exit(code ?? 1));
