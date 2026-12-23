import test from "node:test"
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {spawnSync} from "node:child_process"

const source = readFileSync(new URL("../opencode/plugin-v1.js", import.meta.url), "utf8")
async function plugin(options = {}, client = {}) {
  const js = source.replace("/* ECONOMY_OPTIONS */ {}", () => JSON.stringify(options))
  const mod = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"))
  return mod.default({client, directory:process.cwd()})
}
async function command(hooks, command, tool="bash") {
  const result = {args:{command}}
  await hooks["tool.execute.before"]({tool},result)
  return result.args.command
}
test("RTK only handles selected, simple interactive commands", async () => {
  const fixture = source.replace('import { spawnSync } from "node:child_process"',
    'const spawnSync = (_,args) => ({status:3,stdout:"rtk "+args[2]})')
    .replace("/* ECONOMY_OPTIONS */ {}", '{rtk:"fake"}')
  const mod = await import("data:text/javascript;base64," + Buffer.from(fixture).toString("base64"))
  const hooks = await mod.default({})
  for (const cmd of ["git status","git diff","git diff --cached","git diff --stat","rg needle src"])
    assert.equal(await command(hooks,cmd), "rtk "+cmd)
  for (const cmd of ["git diff --no-index -- a b","git diff --stat --no-index a b","git diff --exit-code",
    "git status --porcelain","git diff --name-only","rg --json a","rg -n a","git.exe status","git status | cat",
    "git status && git diff","git diff > backup","git status\npwd","git push","rtk git status","ls","git diff $(pwd)"])
    assert.equal(await command(hooks,cmd), cmd)
  assert.equal(await command(hooks,"git status","other"),"git status")
  for (const policy of [{permission:{bash:{"git *":"deny"}}},
    {agent:{reviewer:{permission:{bash:{"rg *":"ask"}}}}}, {permissions:[]}]) {
    await hooks.config(policy)
    assert.equal(await command(hooks,"git status"),"git status")
  }
  assert.equal(await command(await plugin(),"git status"),"git status")
  assert.equal(await command(await plugin({rtk:"missing-rtk-eco"}),"git status"),"git status")
})
test("optional real RTK rewrite", {skip: !!spawnSync("rtk",["--version"]).error}, async () => {
  assert.equal(await command(await plugin({rtk:"rtk"}),"git status"),"rtk git status")
})
test("MCP merges without replacing even disabled registrations", async () => {
  const config = {mcp:{serena:{enabled:false}},permission:{bash:"ask"}}
  const hooks = await plugin({mcp:{serena:["serena"],context_mode:["node","server.mjs","--agent","opencode"]}})
  await hooks.config(config)
  assert.deepEqual(config.mcp.serena,{enabled:false})
  assert.equal(config.mcp.context_mode.type,"local")
  assert.deepEqual(config.permission,{bash:"ask"})
})
test("statistics exclude other sessions, duplicates and text, respect provider total",async () => {
  const base = {role:"assistant",sessionID:"current",providerID:"test",modelID:"one",id:"a",
    tokens:{input:5,output:3,reasoning:2,cache:{read:7,write:1},total:16}}
  const data = [base,base,{...base,id:"b",role:"user"},{...base,id:"c",sessionID:"another"},
    {...base,id:"d",modelID:"two",tokens:{input:4,output:2}},{...base,id:"e",tokens:null}]
    .map(info=>({info,parts:[{text:"never return this"}]}))
  const hooks=await plugin({},{session:{messages:async({path})=>{assert.equal(path.id,"current");return {data}}}})
  const raw=await hooks.tool.economy_usage.execute({},{sessionID:"current"})
  const report=JSON.parse(raw)
  assert.equal(report.models["test/one"].total,16)
  assert.equal(report.missing,1)
  assert.deepEqual(report.totals,{messages:2,input:9,output:5,reasoning:2,cacheRead:7,cacheWrite:1,total:null})
  assert.ok(!raw.includes("never return this"))
  await assert.rejects(hooks.tool.economy_usage.execute({},{}),/No active/)
})
