// node --test bugreport-worker/worker.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "./worker.js";

function setup({ allow = true, github = 201 } = {}) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, ...init, body: JSON.parse(init.body) });
    return new Response("{}", { status: github });
  };
  const limiter = { limit: async () => ({ success: allow }) };
  const env = { GITHUB_TOKEN: "t", GITHUB_REPO: "o/r", PER_IP: limiter, EVERYONE: limiter };
  const send = (body, method = "POST") => worker.fetch(new Request("https://w.invalid", {
    method, body: method === "POST" ? body : undefined }), env);
  return { calls, send };
}
const report = (more = {}) => JSON.stringify({ text: "it broke", contact: "", version: "0.3.0", ...more });

test("files an issue in the configured repository", async () => {
  const { calls, send } = setup();
  assert.equal((await send(report())).status, 201);
  assert.equal(calls[0].url, "https://api.github.com/repos/o/r/issues");
  assert.equal(calls[0].headers.Authorization, "Bearer t");
  assert.match(calls[0].body.body, /it broke/);
});
test("text cannot leave its code block", async () => {
  const { calls, send } = setup();
  await send(report({ text: "a\n````\n@someone ![x](https://evil)", contact: "`````" }));
  assert.match(calls[0].body.body, /^``````text\n[\s\S]*\n``````$/);
});
test("the title mentions nobody", async () => {
  const { calls, send } = setup();
  await send(report({ text: "@someone look" }));
  assert.doesNotMatch(calls[0].body.title, /@/);
});
test("only POST", async () => {
  assert.equal((await setup().send(null, "GET")).status, 405);
});
test("rejects junk, empty and oversized bodies", async () => {
  for (const [body, status] of [["nope", 400], ["null", 400], [report({ text: "  " }), 400],
                                [report({ text: "x".repeat(70000) }), 413]]) {
    const { calls, send } = setup();
    assert.equal((await send(body)).status, status);
    assert.equal(calls.length, 0);
  }
});
test("rate limited", async () => {
  const { calls, send } = setup({ allow: false });
  assert.equal((await send(report())).status, 429);
  assert.equal(calls.length, 0);
});
test("GitHub failing is a 502 without details", async () => {
  const response = await setup({ github: 401 }).send(report());
  assert.equal(response.status, 502);
  assert.equal(await response.text(), "could not file the report");
});
test("one IPv6 network is one sender", async () => {
  const keys = [];
  globalThis.fetch = async () => new Response("{}", { status: 201 });
  const env = { GITHUB_TOKEN: "t", GITHUB_REPO: "o/r", EVERYONE: { limit: async () => ({ success: true }) },
                PER_IP: { limit: async ({ key }) => (keys.push(key), { success: true }) } };
  for (const ip of ["2001:db8:1:2::1", "2001:0db8:0001:0002:aaaa:bbbb:cccc:dddd", "203.0.113.7"])
    await worker.fetch(new Request("https://w.invalid", { method: "POST", body: report(),
                                                          headers: { "CF-Connecting-IP": ip } }), env);
  assert.deepEqual(keys, ["2001:db8:1:2", "2001:db8:1:2", "203.0.113.7"]);
});
test("junk does not use up everyone's quota", async () => {
  let used = 0;
  const env = { PER_IP: { limit: async () => ({ success: true }) },
                EVERYONE: { limit: async () => (used++, { success: true }) } };
  await worker.fetch(new Request("https://w.invalid", { method: "POST", body: "nope" }), env);
  assert.equal(used, 0);
});
function withGitHub(patchStatus) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, method: init.method, body: JSON.parse(init.body) });
    return init.method === "PATCH" ? new Response("{}", { status: patchStatus })
      : Response.json({ number: 7 }, { status: 201 });
  };
  const ok = { limit: async () => ({ success: true }) };
  const env = { GITHUB_TOKEN: "t", GITHUB_REPO: "o/r", PER_IP: ok, EVERYONE: ok };
  return { calls, sent: worker.fetch(new Request("https://w.invalid", { method: "POST", body: report() }), env) };
}
test("the title gets the issue's number", async () => {
  const { calls, sent } = withGitHub(200);
  assert.equal((await sent).status, 201);
  assert.deepEqual(calls[1], { url: "https://api.github.com/repos/o/r/issues/7", method: "PATCH",
                               body: { title: "Bug #7 [0.3.0] it broke" } });
});
test("a report is still taken if numbering fails", async () => {
  assert.equal((await withGitHub(500).sent).status, 201);
});
