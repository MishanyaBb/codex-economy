import test from "node:test"
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"

async function setup() {
  const source = readFileSync(new URL("../opencode/plugin.js", import.meta.url),"utf8")
    .replace('import { Schema } from "effect"', 'const Schema = {Struct:x=>x}')
    .replace('import { spawnSync } from "node:child_process"', 'const spawnSync=(_,a)=>({status:3,stdout:"rtk "+a[2]})')
    .replace("/* ECONOMY_OPTIONS */ {}", JSON.stringify({rtk:"rtk",mcp:{existing:["other"],newServer:["node","server.mjs"]}}))
  const plugin = (await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"))).default
  const servers = new Map([["existing",{disabled:true}]])
  const tools = new Map(), checks=[]
  const ctx = {
    location:{directory:"."},
    mcp:{transform:f=>f(servers)},
    permission:{assert:async rule=>checks.push(rule)},
    session:{get:async ({sessionID})=>{
      assert.equal(sessionID,"current")
      return {tokens:{input:10,output:4,reasoning:2,cache:{read:5,write:1}}}
    }},
    tool:{transform:f=>f({get:k=>tools.get(k),add:t=>tools.set(t.name,t)}),
          hook:(name,fn)=>{assert.equal(name,"execute.before");ctx.before=fn}}
  }
  await plugin.setup(ctx)
  return {servers,tools,checks,ctx}
}
test("V2 keeps existing MCP entries",async()=>{
  const {servers}=await setup()
  assert.deepEqual(servers.get("existing"),{disabled:true})
  assert.deepEqual(servers.get("newServer"),{type:"local",command:["node","server.mjs"]})
})
test("V2 counts only the active session",async()=>{
  const tool=(await setup()).tools.get("economy_usage")
  assert.equal(JSON.parse((await tool.execute({},{sessionID:"current"})).content).total,22)
  await assert.rejects(tool.execute({},{}),/No active session/)
})
test("V2 respects command permissions and code mode",async()=>{
  const {ctx,checks}=await setup()
  const event={tool:"shell",agent:"build",sessionID:"current",input:{command:"git status"}}
  await ctx.before({...event,codemode:true})
  await ctx.before({...event,input:{command:"git status | more"}})
  assert.equal(checks.length,0)
  await ctx.before(event)
  assert.equal(event.input.command,"rtk git status")
  assert.deepEqual(checks[0],{sessionID:"current",agent:"build",action:"shell",resources:["git status"]})
  ctx.permission.assert=async()=>{throw Error("denied")}
  event.input.command="git diff"
  await assert.rejects(ctx.before(event),/denied/)
  assert.equal(event.input.command,"git diff")
})
