// OpenCode server plugin. No npm dependencies or access to provider credentials.
import { Schema } from "effect"
import { spawnSync } from "node:child_process"

const settings = /* ECONOMY_OPTIONS */ {}
const supported = /^(?:git status(?: --(?:short|branch))*|git diff(?: --(?:cached|staged|stat))*|rg(?: [a-zA-Z0-9_./][a-zA-Z0-9_./-]*)+)$/
function eligible(cmd) {
  return typeof cmd === "string" && cmd.length <= 2048 && !/[\r\n]/.test(cmd) && supported.test(cmd)
}

function rewrite(cmd, directory) {
  if (!settings.rtk || !eligible(cmd)) return cmd
  // Respect RTK exclusions. Never run the proposed command here or grant permission.
  const result = spawnSync(settings.rtk, ["rewrite", "--", cmd],
    { cwd: directory, encoding: "utf8", timeout: 1500, windowsHide: true, maxBuffer: 8192 })
  const proposed = result.stdout?.trim()
  return [0, 3].includes(result.status) && proposed === "rtk " + cmd ? proposed : cmd
}

export default {
  id: "codex-economy",
  async setup(ctx) {
    await ctx.mcp.transform(editor => {
      for (const [name, command] of Object.entries(settings.mcp ?? {}))
        if (!editor.get(name)) editor.set(name, {type:"local", command})
    })
    if (settings.rtk) await ctx.tool.hook("execute.before", async event => {
      if (event.tool !== "shell" || event.codemode) return
      const command = event.input?.command
      const next = rewrite(command, ctx.location.directory)
      if (next === command) return
      // Check the original command before the host checks the rewritten one.
      await ctx.permission.assert({sessionID:event.sessionID, agent:event.agent,
        action:"shell", resources:[command]})
      event.input = {...event.input, command:next}
    })
    await ctx.tool.transform(editor => {
      if (editor.get("economy_usage")) return
      editor.add({
        name:"economy_usage", description:"Return current OpenCode session token usage. No quota or cost estimates.",
        input:Schema.Struct({}), options:{codemode:false},
        async execute(_, {sessionID}) {
          if (!sessionID) throw new Error("No active session")
          const {tokens:t} = await ctx.session.get({sessionID})
          if (!t) throw new Error("OpenCode session statistics unavailable")
          return {content:JSON.stringify({scope:"current session only", input:t.input, output:t.output,
            reasoning:t.reasoning, cacheRead:t.cache.read, cacheWrite:t.cache.write,
            total:t.input+t.output+t.reasoning+t.cache.read+t.cache.write})}
        }
      })
    })
  }
}
