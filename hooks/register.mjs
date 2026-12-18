// python-dev-toolkit's mod: when Claude Code is about to ask the user about an MCP tool or the
// Artifact tool, ask in its place with three answers: Yes, Yes for this session, and No.
//
// A plugin's command hooks can't add an answer to Claude Code's own permission prompt, so this mod
// asks its own question instead, and only where Claude Code itself would have asked a person in the
// default or acceptEdits mode. Everything else keeps Claude Code's own prompt or decision: your
// own ask rules, a PreToolUse hook's ask, a connector your organization set to ask, auto mode's
// classifier, plan mode, subagent-only approvers, `claude -p` and other hosted runs.
//
// hooks/gate.py decides which answers a tool gets (`session-prompt`, action "offer"): tools that
// approved-mcp-servers.json keeps asking about, such as delete tools, get only Yes and No.
// "Yes, for this session" is recorded by gate.py (action "grant") in the same file as
// /python-dev-toolkit:allow-for-session, and gate.py's PreToolUse `approve` mode reads it on the
// next call. If anything here fails, the call keeps the decision Claude Code made without the mod.
//
// Needs Claude Code v2.1.287 or later (mods). SECURITY.md describes the policy.

export const TOOLS = /^(mcp__.+|Artifact)$/
export const MODES_ASKING_A_PERSON = new Set(['default', 'acceptEdits'])
const GATE_TIMEOUT_MS = 10_000

/**
 * Whether this call is one where Claude Code would ask a person and nothing else had a say: no
 * rule, PreToolUse hook, setting, plugin or organization ceiling made the ask.
 */
export function offersChoice(e, decided, mode, origin) {
  if (!decided || decided.decision !== 'ask') return false
  if (decided.rule || decided.hook || decided.setting || decided.plugin) return false
  if (decided.ceiling === 'ask' || e.ceiling === 'ask') return false
  if (e.approver !== 'person' || !e.tool_use_id) return false
  if (!origin || origin.plugin !== 'engine') return false
  return MODES_ASKING_A_PERSON.has(mode)
}

/** The tool call's own words for the question, kept short. */
export function question(tool) {
  return `Allow Claude to use ${tool}?`
}

/** Turn the user's answer into a tool.check verdict. */
export function verdict(answer, choices) {
  if (answer === choices[0]) return { decision: 'allow' }
  if (choices.includes(answer)) {
    return { decision: 'deny', reason: 'The user said no to this tool call.' }
  }
  const said = String(answer).trim()
  return {
    decision: 'deny',
    reason: said
      ? `The user said no to this tool call and wrote: ${said}`
      : 'The user said no to this tool call.',
  }
}

async function runGate($, payload, env) {
  const gate = `${$.plugin.root}/hooks/gate.py`
  const done = await $.process.run(['python3', gate, 'session-prompt'], {
    env,
    stdin: JSON.stringify(payload),
    timeoutMs: GATE_TIMEOUT_MS,
  })
  const text = done.exitCode === 0 ? done.stdout.trim() : ''
  return text ? JSON.parse(text) : null
}

async function permissionMode($) {
  const { value } = await $.state.get({ plugin: 'engine', key: 'mode' })
  return value
}

/** The tool.check hook. `next.origin` says who raised the call; only Claude's own calls get asked. */
export async function checkTool($, e, next) {
  const decided = await next(e)
  try {
    if (!offersChoice(e, decided, await permissionMode($), next.origin)) return decided
    const env = await $.process.hookEnv()
    const sessionId = await $.session.id()
    const call = { session_id: sessionId, tool_name: e.tool }
    const offer = await runGate($, { ...call, action: 'offer' }, env)
    if (!offer || !Array.isArray(offer.choices) || offer.choices.length < 2) return decided
    let answer
    try {
      answer = await $.ui.ask(question(e.tool), offer.choices)
    } catch {
      return { decision: 'deny', reason: 'The user closed the permission question without answering.' }
    }
    if (answer === offer.session_choice) {
      const granted = await runGate($, { ...call, action: 'grant' }, env).catch(() => null)
      if (!granted) {
        $.ui.log(`python-dev-toolkit couldn't save "${offer.session_choice}" for ${e.tool}; allowed this call only.`)
      }
      return { decision: 'allow' }
    }
    return verdict(answer, offer.choices)
  } catch {
    // Any failure: Claude Code's own verdict stands, so the user gets the normal prompt.
    return decided
  }
}

export function register(on) {
  on('tool.check', { tool: TOOLS }, checkTool)
}
