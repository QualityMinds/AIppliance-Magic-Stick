// SPDX-License-Identifier: BUSL-1.1
// Local, deterministic OpenAI-compatible test endpoint. Never log requests
// (even though this fixture only accepts its own non-credential test value).
const http = require("node:http");

const model = process.env.FIXTURE_MODEL;
const key = process.env.FIXTURE_KEY;
const text = "Magic Stick local model stream works.";
const usage = {prompt_tokens: 4, completion_tokens: 7, total_tokens: 11};
const stats = {accepted: 0, streamed: 0, rejected: 0, readProbes: 0, successfulReads: 0};
const meta = {id: "chatcmpl-magicstick-fixture", created: 1, model};

function json(response, status, body) {
  response.writeHead(status, {"Content-Type": "application/json"});
  response.end(JSON.stringify(body));
}

http.createServer((request, response) => {
  if (request.url === "/health") return json(response, 200, stats);
  if (request.headers.authorization !== "Bearer " + key) {
    stats.rejected++;
    return json(response, 401, {error: {message: "Fixture key not accepted."}});
  }
  if (request.method === "GET" && request.url === "/v1/models") {
    return json(response, 200, {object: "list", data: [{id: model, object: "model", owned_by: "fixture"}]});
  }
  if (request.method !== "POST" || request.url !== "/v1/chat/completions") {
    return json(response, 404, {error: {message: "Unexpected fixture route."}});
  }
  let bytes = "";
  request.on("data", (chunk) => {
    bytes += chunk;
    if (bytes.length > 1024 * 1024) request.destroy();
  });
  request.on("end", () => {
    let body;
    try { body = JSON.parse(bytes); } catch { return json(response, 400, {}); }
    if (body.model !== model || !Array.isArray(body.messages)) {
      stats.rejected++;
      return json(response, 404, {error: {message: "Unexpected fixture model."}});
    }
    stats.accepted++;
    // An opt-in request to use the real OpenCode read tool. Only this fixture's
    // own workspace file and fixed probe text are ever involved.
    const asksForRead = body.messages.some((item) => item.role === "user" &&
      (JSON.stringify(item.content) || "").includes("magicstick fixture verify workspace read"));
    const toolResult = asksForRead ? body.messages.find((item) => item.role === "tool") : undefined;
    if (asksForRead && !toolResult) stats.readProbes++;
    if (toolResult) {
      if ((JSON.stringify(toolResult.content) || "").includes("isolated-shared-workspace")) stats.successfulReads++;
    }
    if (!body.stream) {
      return json(response, 200, {
        ...meta, object: "chat.completion", usage,
        choices: [{index: 0, message: {role: "assistant", content: text}, finish_reason: "stop"}],
      });
    }
    stats.streamed++;
    response.writeHead(200, {"Content-Type": "text/event-stream"});
    const chunk = (delta, reason, extra = {}) => response.write(
      "data: " + JSON.stringify({
        ...meta, object: "chat.completion.chunk", ...extra,
        choices: [{index: 0, delta, finish_reason: reason}],
      }) + "\n\n",
    );
    if (asksForRead && !toolResult && body.tools?.some((tool) => tool.function?.name === "read")) {
      chunk({role: "assistant", tool_calls: [{index: 0, id: "call_magicstick_read",
        type: "function", function: {name: "read", arguments: '{"path":"terminal-proof.txt"}'}}]}, null);
      chunk({}, "tool_calls", {usage});
      return response.end("data: [DONE]\n\n");
    }
    chunk({role: "assistant", content: text}, null);
    setTimeout(() => {
      chunk({}, "stop", {usage});
      response.end("data: [DONE]\n\n");
    }, 75);
  });
}).listen(4000, "0.0.0.0");
