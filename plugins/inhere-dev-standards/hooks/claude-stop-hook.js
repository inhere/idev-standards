#!/usr/bin/env node
/**
 * Claude Code Stop hook adapter for IDEV-STD SUPMODE continuation.
 *
 * The continuation decision is delegated to the central
 * scripts/continuation_check.py engine; this adapter only maps its result to
 * the Claude Stop hook contract and applies a cooldown.
 *
 * Claude contract (hooks reference): exit 0 lets Claude stop; exit 2 blocks the
 * stop and feeds STDERR back to Claude as the reason. Stdout JSON is not parsed
 * on exit 2, so the human-readable reason goes to stderr and the structured
 * CONTINUE_REMINDER (for an external runner) goes to stdout.
 *
 * Checker dispatch order: try the `idevstd` PATH binary first
 * (`idevstd script continuation_check --state <file>`, routed to the
 * workspace-pinned release's continuation_check.py). If that binary is not
 * installed (spawnSync ENOENT), fall back to the interpreter-discovery loop
 * that runs this checkout's scripts/continuation_check.py directly. Any other
 * failure (non-ENOENT error, empty stdout, invalid JSON) keeps the existing
 * fail-closed STOP/INVALID_STATE mapping regardless of which path produced it.
 *
 * Environment (shared with the Codex wrapper):
 *   IDEV_SUPMODE_STATE_FILE      state path, default .claude/supmode/state.json
 *   IDEV_SUPMODE_COOLDOWN_FILE   cooldown marker, default <state>.cooldown
 *   IDEV_SUPMODE_COOLDOWN_MS     cooldown window, default 60000
 *   IDEV_STD_BIN                 idevstd binary name/path, default 'idevstd'
 *   IDEV_STD_PYTHON              explicit interpreter; else python3, then python
 */
const fs = require('fs');
const path = require('path');
const cp = require('child_process');

const cwd = process.cwd();
const statePath = path.resolve(cwd, process.env.IDEV_SUPMODE_STATE_FILE || '.claude/supmode/state.json');
const cooldownPath = path.resolve(cwd, process.env.IDEV_SUPMODE_COOLDOWN_FILE || `${statePath}.cooldown`);
const cooldownMs = Number(process.env.IDEV_SUPMODE_COOLDOWN_MS || 60000);
const checker = path.resolve(__dirname, '..', 'scripts', 'continuation_check.py');

function readJson(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
}

function writeJson(file, value) {
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, `${JSON.stringify(value, null, 2)}\n`);
  } catch (_) { /* cooldown is best effort */ }
}

function readHookInput() {
  try { return JSON.parse(fs.readFileSync(0, 'utf8')); } catch (_) { return {}; }
}

function interpreters() {
  return process.env.IDEV_STD_PYTHON ? [process.env.IDEV_STD_PYTHON] : ['python3', 'python'];
}

function decisionFromResult(result, notFoundMessage) {
  if (result.error || !result.stdout) {
    return { decision: 'STOP', reason_code: 'INVALID_STATE', message: notFoundMessage || 'Unable to run continuation checker' };
  }
  try { return JSON.parse(result.stdout.trim()); } catch (_) {
    return { decision: 'STOP', reason_code: 'INVALID_STATE', message: 'Continuation checker returned invalid JSON' };
  }
}

function runViaIdevStdBin() {
  const bin = process.env.IDEV_STD_BIN || 'idevstd';
  // stderr is inherited (not captured) so the binary's own diagnostics -
  // including its IDEV_STD_TRACE=1 trace line - reach this hook's stderr
  // directly; stdout is piped for JSON parsing below.
  const result = cp.spawnSync(bin, ['script', 'continuation_check', '--state', statePath], {
    cwd, encoding: 'utf8', windowsHide: true, stdio: ['ignore', 'pipe', 'inherit'],
  });
  if (result.error && result.error.code === 'ENOENT') return null; // binary not installed; fall back
  return decisionFromResult(result, 'Unable to run continuation checker');
}

function runViaInterpreterLoop() {
  for (const python of interpreters()) {
    const result = cp.spawnSync(python, [checker, '--state', statePath], { cwd, encoding: 'utf8', windowsHide: true });
    if (result.error && result.error.code === 'ENOENT') continue; // try the next interpreter name
    return decisionFromResult(result, 'Unable to run continuation checker');
  }
  return { decision: 'STOP', reason_code: 'INVALID_STATE', message: 'No Python interpreter found for continuation checker' };
}

function runChecker() {
  const viaBin = runViaIdevStdBin();
  if (viaBin !== null) return viaBin;
  return runViaInterpreterLoop();
}

// Loop guard: Claude sets stop_hook_active when a Stop hook already blocked this turn.
if (readHookInput().stop_hook_active === true) process.exit(0);

const decision = runChecker();
if (decision.decision !== 'CONTINUE') process.exit(0);

const next = decision.next_task || {};
const key = `${next.id || ''}:${decision.reason_code || ''}`;
const now = Date.now();
const previous = readJson(cooldownPath);
if (previous && previous.key === key && now - Number(previous.at || 0) < cooldownMs) process.exit(0);
writeJson(cooldownPath, { key, at: now });

const resumeAction = decision.resume_action || 'READ_STATE_AND_DISPATCH_NEXT_TASK';
const reason = [
  'SUPMODE continuation required: the supervisor stopped while work remains.',
  next.id ? `Next task: ${next.id}${next.title ? `: ${next.title}` : ''}` : '',
  `Reason: ${decision.reason_code || 'NEXT_TASK_AVAILABLE'}`,
  `Execution mode: ${decision.execution_mode || 'UNKNOWN'}`,
  `Resume action: ${resumeAction}`,
  '',
  'Read the current SUPMODE state and plan, reconcile them, then continue with the next task '
    + '(dispatch it to a subagent in SUPERVISED_DELEGATION mode).',
  'Do not wait for user input unless the latest state is blocked or waiting for a decision.',
].filter(Boolean).join('\n');

process.stdout.write(`${JSON.stringify({
  type: 'CONTINUE_REMINDER',
  protocol_version: '1',
  reason_code: decision.reason_code,
  execution_mode: decision.execution_mode,
  next_task: next,
  resume_action: resumeAction,
  state_file: statePath,
})}\n`);
process.stderr.write(`${reason}\n`);
process.exit(2);
