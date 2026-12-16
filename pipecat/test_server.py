"""Run from pipecat/ with the service dependencies and a built static/ directory."""
import json
import os
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from fastapi.testclient import TestClient
from pipecat.frames.protobufs.frames_pb2 import Frame
from starlette.websockets import WebSocketDisconnect

SETTINGS = dict(sttService="stt:8000", ttsService="tts:8001", language="de",
                model="local-chat", sttModel="whisper", voice="test")

with patch.dict(os.environ, SETTINGS=json.dumps(SETTINGS)):
    import server


@contextmanager
def stub_endpoints():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, body, self.headers.get("Authorization")))
            if self.path == "/v1/audio/transcriptions":
                content_type = "application/json"
                response = b'{"text":"Hallo"}'
            elif self.path == "/v1/chat/completions":
                content_type = "text/event-stream"
                chunk = {
                    "id": "test", "object": "chat.completion.chunk", "model": "local-chat", "created": 1,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hello."},
                                 "finish_reason": "stop"}],
                }
                if len(requests) == 1 and json.loads(body).get("tools"):
                    call = {"index": 0, "id": "call_1", "type": "function",
                            "function": {"name": "quote", "arguments": '{"count":3}'}}
                    chunk["choices"][0].update(delta={"role": "assistant", "tool_calls": [call]},
                                               finish_reason="tool_calls")
                response = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode()
            elif self.path == "/v1/audio/speech":
                content_type = "application/octet-stream"
                response = bytes(4800)
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever)
        thread.start()
        try:
            with patch.dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"):
                yield f"http://127.0.0.1:{httpd.server_port}/v1", requests
        finally:
            httpd.shutdown()
            thread.join()


class RecognitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_transcription(self):
        with stub_endpoints() as (url, requests), patch.object(server, "stt_url", url):
            stt = server.recognition()
            result = await stt._transcribe(bytes(16000))
        self.assertEqual(result.text, "Hallo")
        [(path, data, bearer)] = requests
        self.assertEqual(path, "/v1/audio/transcriptions")
        self.assertEqual(bearer, "Bearer local")
        self.assertIn(b"whisper", data)
        self.assertIn(b"\r\nde\r\n", data)

    @patch.dict(os.environ, LITELLM_API_KEY="fixture-instance-key")
    async def test_litellm_transcription_uses_exact_alias_and_instance_key(self):
        with (
            stub_endpoints() as (url, requests),
            patch.dict(server.settings, sttService="litellm", sttModel="catalog/stt.v1"),
            patch.object(server, "llm_url", url),
        ):
            result = await server.recognition()._transcribe(bytes(16000))
        self.assertEqual(result.text, "Hallo")
        [(path, data, bearer)] = requests
        self.assertEqual((path, bearer), ("/v1/audio/transcriptions", "Bearer fixture-instance-key"))
        self.assertIn(b"\r\ncatalog/stt.v1\r\n", data)

    @patch.dict(os.environ, LITELLM_API_KEY="fixture-instance-key")
    async def test_preserves_configured_language_codes_in_speech_requests(self):
        for service in ("stt:8000", "litellm"):
            for code in ("pl", "pt-BR", "qaa-demo"):
                with (
                    self.subTest(service=service, language=code),
                    stub_endpoints() as (url, requests),
                    patch.dict(server.settings, sttService=service, language=code),
                    patch.multiple(server, llm_url=url, stt_url=url),
                ):
                    result = await server.recognition()._transcribe(bytes(16000))
                    self.assertEqual(result.text, "Hallo")
                    [(path, body, _)] = requests
                    self.assertEqual(path, "/v1/audio/transcriptions")
                    self.assertIn(b'name="language"\r\n\r\n' + code.encode("ascii") + b"\r\n", body)


@contextmanager
def voice_session():
    finished = threading.Event()

    async def observed_app(scope, receive, send):
        await server.app(scope, receive, send)
        if scope["type"] == "websocket":
            finished.set()

    with TestClient(observed_app) as client:
        with client.websocket_connect("/voice", headers={"origin": "https://testserver"}) as socket:
            yield socket
            # TestClient cancels the ASGI task on context exit. Give the real
            # disconnect handler a chance to stop the pipeline before that.
            socket.close()
            if not finished.wait(timeout=5):
                raise AssertionError("Voice pipeline did not finish after client disconnect")


class SessionTests(unittest.TestCase):
    @patch.dict(os.environ, LITELLM_API_KEY="fixture-instance-key")
    def test_handler_result_reaches_next_prompt_and_audio(self):
        program = server.Conversation(dict(flow="""initial_node: first
nodes:
  first:
    task_messages: [{role: developer, content: Use the quote tool}]
    functions: [{name: quote, transition_to: final}]
  final:
    task_messages: [{role: developer, content: "The total is {{ total }}."}]
""", flowVariables='{"price":8}', flowHandlers="""
def quote(state, count: int):
    state["total"] = state["price"] * count
    return {"total": state["total"]}
"""))
        with stub_endpoints() as (gateway, requests), patch.multiple(
                server, conversation=program, llm_url=gateway, tts_url=gateway):
            with voice_session() as socket:
                frame = Frame()
                frame.message.data = json.dumps(dict(label="rtvi-ai", type="client-ready", id="1",
                                                     data={"version": "2.3.0"}))
                socket.send_bytes(frame.SerializeToString())
                for _ in range(60):
                    if Frame.FromString(socket.receive_bytes()).HasField("audio"):
                        break
                else:
                    self.fail("No audio after tool call")
        chats = [json.loads(body) for path, body, _ in requests if path == "/v1/chat/completions"]
        self.assertEqual(chats[0]["tools"][0]["function"]["name"], "quote")
        self.assertIn("The total is 24.", json.dumps(chats[-1]["messages"]))

    def test_origin_and_endpoint(self):
        with self.assertRaises(ValueError):
            server.endpoint("https://example.com")
        self.assertEqual(server.endpoint("stt:8000"), "http://stt.ai.svc.cluster.local:8000/v1")
        with TestClient(server.app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            for path in ("/", "/editor/", "/monaco/vs/loader.js", "/monaco-license.txt", "/monaco-notices.txt"):
                self.assertEqual(client.get(path).status_code, 200)
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/voice", headers={"origin": "https://example.com"}):
                    self.fail("Cross-origin connection accepted")

    @patch.dict(os.environ, LITELLM_API_KEY="fixture-instance-key")
    def test_session(self):
        for use_litellm in (False, True):
            with self.subTest(litellm_tts=use_litellm):
                with (
                    stub_endpoints() as (gateway, gateway_requests),
                    stub_endpoints() as (direct, direct_requests),
                    patch.multiple(server, llm_url=gateway, tts_url=direct),
                    patch.dict(server.settings, ttsService="litellm" if use_litellm else "tts:8001",
                               ttsModel="catalog/tts.v2" if use_litellm else ""),
                ):
                    with voice_session() as socket:
                        frame = Frame()
                        frame.message.data = json.dumps(dict(label="rtvi-ai", type="client-ready", id="1",
                                                             data={"version": "2.3.0"}))
                        socket.send_bytes(frame.SerializeToString())
                        for _ in range(30):
                            reply = Frame.FromString(socket.receive_bytes())
                            if reply.HasField("audio"):
                                break
                        self.assertTrue(reply.HasField("audio"))
                self.assertEqual([path for path, _, _ in gateway_requests],
                                 ["/v1/chat/completions", "/v1/audio/speech"] if use_litellm else ["/v1/chat/completions"])
                self.assertEqual([path for path, _, _ in direct_requests], [] if use_litellm else ["/v1/audio/speech"])
                _, llm_body, llm_bearer = gateway_requests[0]
                self.assertEqual(json.loads(llm_body)["model"], "local-chat")
                self.assertEqual(llm_bearer, "Bearer fixture-instance-key")
                _, tts_body, tts_bearer = gateway_requests[1] if use_litellm else direct_requests[0]
                self.assertEqual(json.loads(tts_body)["voice"], "test")
                self.assertEqual(json.loads(tts_body)["model"], "catalog/tts.v2" if use_litellm else "tts-1")
                self.assertEqual(tts_bearer, "Bearer fixture-instance-key" if use_litellm else "Bearer local")
