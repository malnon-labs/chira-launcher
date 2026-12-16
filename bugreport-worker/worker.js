// Chira's "Send anonymously": takes a bug report and files it as an issue in a private GitHub repository.
// The token lives here as a secret, never in the app. Nothing about the sender is stored or forwarded.
const MAX_BYTES = 64 * 1024;
const say = (status, text) => new Response(text, { status });

// An IPv6 sender owns a whole /64, so the limit counts the network, not the address.
function senderKey(ip) {
  if (!ip.includes(":")) return ip;
  const [head, tail = ""] = ip.split("::");
  const left = head ? head.split(":") : [], right = tail ? tail.split(":") : [];
  const groups = [...left, ...Array(Math.max(0, 8 - left.length - right.length)).fill("0"), ...right];
  return groups.slice(0, 4).map((g) => parseInt(g, 16).toString(16)).join(":");
}

async function readLimited(request) {
  if (!request.body) return "";
  const parts = [];
  let size = 0;
  for await (const chunk of request.body) {
    size += chunk.byteLength;
    if (size > MAX_BYTES) return null;
    parts.push(chunk);
  }
  return new Blob(parts).text();
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return say(405, "POST only");
    const ip = request.headers.get("CF-Connecting-IP") ?? "unknown";
    if (!(await env.PER_IP.limit({ key: senderKey(ip) })).success) return say(429, "too many reports");
    const raw = await readLimited(request);
    if (raw === null) return say(413, "too large");
    let data;
    try { data = JSON.parse(raw); } catch { return say(400, "not JSON"); }
    const str = (v) => (typeof v === "string" ? v.trim() : "");
    const text = str(data?.text);
    if (!text) return say(400, "empty report");
    const contact = str(data.contact).slice(0, 200);
    const version = str(data.version).replace(/[^\w.-]/g, "").slice(0, 20);

    let content = text + (contact ? `\n\nContact: ${contact}` : "");
    const longest = Math.max(2, ...(content.match(/`+/g) ?? []).map((run) => run.length));
    const fence = "`".repeat(longest + 1);
    let body = `${fence}text\n${content}\n${fence}`;
    if (body.length > 65000) return say(413, "too large");     // GitHub's own limit is 65536
    const first = text.split("\n").map((l) => l.trim())
      .find((l) => l && !l.startsWith("**") && !l.startsWith("(")) ?? "no description";
    const title = `[${version || "?"}] ${first.replace(/[@#]/g, "").slice(0, 90)}`;

    if (!(await env.EVERYONE.limit({ key: "all" })).success) return say(429, "too many reports");

    const github = (method, path, data) => fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/issues${path}`, {
      method,
      headers: { Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
                 "User-Agent": "chira-bugreport-worker", "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    const answer = await github("POST", "", { title, body });
    if (answer.ok) {
      try {   // GitHub picks the number, so it goes into the title afterwards; the report is filed either way
        const { number } = await answer.json();
        if (number) {
          const renamed = await github("PATCH", `/${number}`, { title: `Bug #${number} ${title}` });
          if (!renamed.ok) console.error("could not number the report", renamed.status);
        }
      } catch (error) { console.error("could not number the report", String(error)); }
      return say(201, "ok");
    }
    console.error("GitHub said", answer.status, (await answer.text()).slice(0, 300));  // wrangler tail; no report text
    return say(502, "could not file the report");
  },
};
