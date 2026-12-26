// Tests for hooks/register.mjs, python-dev-toolkit's mod. Run with: node --test tests/
//
// The mods API ($) is faked; $.process.run runs the real hooks/gate.py, so the answers offered and
// the session grant are gate.py's own.

import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { afterEach, beforeEach, describe, test } from 'node:test'
import { fileURLToPath } from 'node:url'

import { checkTool, offersChoice, register, TOOLS, verdict } from '../hooks/register.mjs'

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)))
const DOCS_TOOL = 'mcp__claude_ai_Claude_Docs__create'
const DOCS_DELETE = 'mcp__claude_ai_Claude_Docs__delete'
const OTHER_TOOL = 'mcp__linear__create_issue'
const ENGINE = { plugin: 'engine', tier: 'core' }

const call = (tool, extra = {}) => ({ tool, input: {}, tool_use_id: 'toolu_1', approver: 'person', ...extra })
const ask = (extra = {}) => ({ decision: 'ask', ...extra })

function nextReturning(decided, origin = ENGINE) {
  const next = async () => decided
  next.origin = origin
  return next
}

let data
let asked

function fakeDollar({ answer, mode = 'default', hooksOn = true } = {}) {
  asked = []
  return {
    plugin: { root: ROOT, name: 'python-dev-toolkit' },
    state: { get: async () => ({ value: mode, version: 1 }) },
    session: { id: async () => 'session-1' },
    process: {
      hookEnv: async () => ({ CLAUDE_PLUGIN_DATA: data, CLAUDE_PROJECT_DIR: data }),
      run: async (argv, init) => {
        const env = { ...process.env, ...init.env }
        if (!hooksOn) env.PYTHON_DEV_TOOLKIT_HOOKS_IS_ON = 'false'
        const done = spawnSync(argv[0], argv.slice(1), { input: init.stdin, env, encoding: 'utf8' })
        return { exitCode: done.status ?? 1, stdout: done.stdout, stderr: done.stderr }
      },
    },
    ui: {
      ask: async (question, options) => {
        asked.push({ question, options })
        if (answer instanceof Error) throw answer
        return answer
      },
      log: () => {},
    },
  }
}

function gateApprove(tool) {
  const payload = { hook_event_name: 'PreToolUse', tool_name: tool, session_id: 'session-1', cwd: data }
  const done = spawnSync('python3', [join(ROOT, 'hooks', 'gate.py'), 'approve'], {
    input: JSON.stringify(payload),
    env: { ...process.env, CLAUDE_PLUGIN_DATA: data, CLAUDE_PROJECT_DIR: data },
    encoding: 'utf8',
  })
  return done.stdout.trim()
}

beforeEach(() => {
  data = mkdtempSync(join(tmpdir(), 'pdt-mod-'))
})
afterEach(() => rmSync(data, { recursive: true, force: true }))

describe('offersChoice', () => {
  test('asks only where Claude Code would ask a person and nothing else made the ask', () => {
    assert.equal(offersChoice(call(OTHER_TOOL), ask(), 'default', ENGINE), true)
    assert.equal(offersChoice(call(OTHER_TOOL), ask(), 'acceptEdits', ENGINE), true)
  })

  test('leaves allow and deny alone', () => {
    assert.equal(offersChoice(call(OTHER_TOOL), { decision: 'allow' }, 'default', ENGINE), false)
    assert.equal(offersChoice(call(OTHER_TOOL), { decision: 'deny' }, 'default', ENGINE), false)
  })

  test("leaves the user's own ask rules, hooks, settings and other plugins' asks to Claude Code", () => {
    for (const extra of [{ rule: 'mcp__linear' }, { hook: 'PreToolUse' }, { setting: 'x' }, { plugin: 'other' }]) {
      assert.equal(offersChoice(call(OTHER_TOOL), ask(extra), 'default', ENGINE), false, JSON.stringify(extra))
    }
  })

  test('leaves an organization ask ceiling to Claude Code', () => {
    assert.equal(offersChoice(call(OTHER_TOOL), ask({ ceiling: 'ask' }), 'default', ENGINE), false)
    assert.equal(offersChoice(call(OTHER_TOOL, { ceiling: 'ask' }), ask(), 'default', ENGINE), false)
  })

  test('leaves auto, plan, dontAsk and bypass modes, hosts and queries alone', () => {
    for (const mode of ['auto', 'plan', 'dontAsk', 'bypassPermissions', undefined]) {
      assert.equal(offersChoice(call(OTHER_TOOL), ask(), mode, ENGINE), false, String(mode))
    }
    assert.equal(offersChoice(call(OTHER_TOOL, { approver: 'host' }), ask(), 'default', ENGINE), false)
    assert.equal(offersChoice(call(OTHER_TOOL, { approver: undefined }), ask(), 'default', ENGINE), false)
    assert.equal(offersChoice(call(OTHER_TOOL, { tool_use_id: undefined }), ask(), 'default', ENGINE), false)
    assert.equal(offersChoice(call(OTHER_TOOL), ask(), 'default', { plugin: 'other-mod' }), false)
  })
})

describe('checkTool', () => {
  test('offers three answers, and "Yes, for this session" stops the next prompt for that tool', async () => {
    const $ = fakeDollar({ answer: 'Yes, for this session' })
    assert.deepEqual(await checkTool($, call(OTHER_TOOL), nextReturning(ask())), { decision: 'allow' })
    assert.deepEqual(asked[0].options, ['Yes', 'Yes, for this session', 'No'])
    const grants = JSON.parse(readFileSync(join(data, 'gate', 'session-1', 'session-allowed-tools.json'), 'utf8'))
    assert.deepEqual(grants, [OTHER_TOOL])
    assert.match(gateApprove(OTHER_TOOL), /"permissionDecision": "allow"/)
    assert.equal(gateApprove('mcp__linear__delete_issue'), '')
  })

  test('Yes allows this call only', async () => {
    const $ = fakeDollar({ answer: 'Yes' })
    assert.deepEqual(await checkTool($, call(OTHER_TOOL), nextReturning(ask())), { decision: 'allow' })
    assert.equal(gateApprove(OTHER_TOOL), '')
  })

  test('No, a typed answer, or closing the question denies', async () => {
    let result = await checkTool(fakeDollar({ answer: 'No' }), call(OTHER_TOOL), nextReturning(ask()))
    assert.equal(result.decision, 'deny')
    result = await checkTool(fakeDollar({ answer: 'use the other server' }), call(OTHER_TOOL), nextReturning(ask()))
    assert.equal(result.decision, 'deny')
    assert.match(result.reason, /use the other server/)
    result = await checkTool(fakeDollar({ answer: new Error('dismissed') }), call(OTHER_TOOL), nextReturning(ask()))
    assert.equal(result.decision, 'deny')
  })

  test('a tool the approved list keeps asking about gets only Yes and No', async () => {
    const $ = fakeDollar({ answer: 'Yes' })
    assert.deepEqual(await checkTool($, call(DOCS_DELETE), nextReturning(ask())), { decision: 'allow' })
    assert.deepEqual(asked[0].options, ['Yes', 'No'])
  })

  test("Claude Code's own decision stands when the mod doesn't ask", async () => {
    const decided = ask({ rule: DOCS_TOOL })
    const $ = fakeDollar({ answer: 'Yes' })
    assert.equal(await checkTool($, call(DOCS_TOOL), nextReturning(decided)), decided)
    assert.equal(asked.length, 0)
  })

  test("with PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false, Claude Code's own prompt stays", async () => {
    const decided = ask()
    const $ = fakeDollar({ answer: 'Yes', hooksOn: false })
    assert.equal(await checkTool($, call(OTHER_TOOL), nextReturning(decided)), decided)
    assert.equal(asked.length, 0)
  })

  test("offers no session answer for Bash, and leaves a hook's ask on a command alone", async () => {
    for (const decided of [ask(), ask({ hook: 'PreToolUse' })]) {
      const $ = fakeDollar({ answer: 'Yes, for this session' })
      assert.equal(await checkTool($, call('Bash'), nextReturning(decided)), decided)
      assert.equal(asked.length, 0)
    }
  })

  test("if the mods API fails, Claude Code's own decision stands", async () => {
    const decided = ask()
    const $ = fakeDollar({ answer: 'Yes' })
    $.process.hookEnv = async () => {
      throw new Error('not available here')
    }
    assert.equal(await checkTool($, call(OTHER_TOOL), nextReturning(decided)), decided)
  })
})

test('register hooks tool.check for MCP tools and Artifact only', () => {
  const seen = []
  register((event, matcher, hook) => seen.push({ event, matcher, hook }))
  assert.equal(seen.length, 1)
  assert.equal(seen[0].event, 'tool.check')
  assert.equal(seen[0].matcher.tool, TOOLS)
  for (const tool of ['mcp__x__y', 'Artifact']) assert.ok(TOOLS.test(tool), tool)
  for (const tool of ['Bash', 'Edit', 'Write', 'WebFetch', 'mcp__']) assert.ok(!TOOLS.test(tool), tool)
})

test('verdict', () => {
  assert.deepEqual(verdict('Yes', ['Yes', 'No']), { decision: 'allow' })
  assert.equal(verdict('No', ['Yes', 'No']).decision, 'deny')
})
