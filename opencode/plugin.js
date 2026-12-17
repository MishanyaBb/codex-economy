// OpenCode server plugin. No npm dependencies or access to provider credentials.
import { spawnSync } from "node:child_process"

const settings = /* ECONOMY_OPTIONS */ {}
const supported = /^(?:git status(?: --(?:short|branch))*|git diff(?: --(?:cached|staged|stat))*|rg(?: [a-zA-Z0-9_./][a-zA-Z0-9_./-]*)+)$/
function eligible(cmd) {
  return typeof cmd === "string" && cmd.length <= 2048 && !/[\r\n]/.test(cmd) && supported.test(cmd)
}

// OpenCode evaluates the rewritten command. Keep the original whenever a
// project or agent has command-specific rules, including ask and deny rules.
function scopedShellPolicy(config) {
  const entries = [config, ...Object.values(config.agent ?? {}), ...Object.values(config.agents ?? {})]
  return entries.some(entry => {
    const bash = entry?.permission?.bash
    return (bash && typeof bash === "object") || entry?.permissions != null
  })
}

function rewrite(cmd, directory) {
  if (!settings.rtk || !eligible(cmd)) return cmd
  // Respect RTK exclusions. Never run the proposed command here or grant permission.
  const result = spawnSync(settings.rtk, ["rewrite", "--", cmd],
    { cwd: directory, encoding: "utf8", timeout: 1500, windowsHide: true, maxBuffer: 8192 })
  const proposed = result.stdout?.trim()
  return [0, 3].includes(result.status) && proposed === "rtk " + cmd ? proposed : cmd
}

function summarize(rows, sessionID) {
  const models = new Map(), seen = new Set()
  let missing = 0, pending = 0
  for (const {info} of rows) {
    if (info?.role !== "assistant" || info.sessionID !== sessionID || !info.id || seen.has(info.id)) continue
    seen.add(info.id)
    if (info.time && !info.time.completed) { pending++; continue }
    const t = info.tokens
    if (!Number.isFinite(t?.input) || !Number.isFinite(t?.output)) { missing++; continue }
    const name = (info.providerID ?? "?") + "/" + (info.modelID ?? "?")
    const m = models.get(name) ?? {messages:0,input:0,output:0,reasoning:0,cacheRead:0,cacheWrite:0,total:0}
    m.messages++
    m.input += t.input
    m.output += t.output
    m.reasoning += t.reasoning ?? 0
    m.cacheRead += t.cache?.read ?? 0
    m.cacheWrite += t.cache?.write ?? 0
    // Use provider totals only. Reasoning may already be counted as output.
    m.total = Number.isFinite(t.total) && m.total !== null ? m.total + t.total : null
    models.set(name, m)
  }
  const totals = {}
  for (const key of ["messages","input","output","reasoning","cacheRead","cacheWrite","total"]) {
    const values = [...models.values()].map(m => m[key])
    totals[key] = values.length && values.every(Number.isFinite) ? values.reduce((a,b)=>a+b,0) : null
  }
  return JSON.stringify({scope:"current session only",missing,pending,totals,models:Object.fromEntries(models)})
}

export default async function Economy({client, directory}) {
  let scoped = false
  return {
    config: async config => {
      scoped = scopedShellPolicy(config)
      for (const [name,command] of Object.entries(settings.mcp ?? {})) {
        config.mcp ??= {}
        if (!(name in config.mcp)) config.mcp[name] = {type:"local",command,enabled:true}
      }
    },
    "tool.execute.before": async ({tool}, output) => {
      if (scoped || tool !== "bash" || !output.args?.command) return
      output.args.command = rewrite(output.args.command, directory)
    },
    tool: {
      economy_usage: {
        description: "Read OpenCode token counts for this session only, grouped by provider/model. No cost or quota estimates.",
        args: {},
        async execute(_, {sessionID}) {
          if (!sessionID) throw new Error("No active session")
          const result = await client.session.messages({path:{id:sessionID},query:{directory}})
          if (result.error || !Array.isArray(result.data)) throw new Error("OpenCode session statistics unavailable")
          return summarize(result.data, sessionID)
        }
      }
    }
  }
}
