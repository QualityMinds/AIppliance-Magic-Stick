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
            requests.append((self.path, body))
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
        [(path, data)] = requests
        self.assertEqual(path, "/v1/audio/transcriptions")
        self.assertIn(b"whisper", data)
        self.assertIn(b"\r\nde\r\n", data)


class SessionTests(unittest.TestCase):
    def test_origin_and_endpoint(self):
        with self.assertRaises(ValueError):
            server.endpoint("https://example.com")
        self.assertEqual(server.endpoint("stt:8000"), "http://stt.ai.svc.cluster.local:8000/v1")
        with TestClient(server.app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            for path in ("/", "/editor/"):
                self.assertEqual(client.get(path).status_code, 200)
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/voice", headers={"origin": "https://example.com"}):
                    self.fail("Cross-origin connection accepted")

    @patch.dict(os.environ, LITELLM_API_KEY="test")
    def test_session(self):
        with (
            stub_endpoints() as (url, requests),
            patch.multiple(server, llm_url=url, stt_url=url, tts_url=url),
            TestClient(server.app) as client,
        ):
            with client.websocket_connect("/voice", headers={"origin": "https://testserver"}) as socket:
                frame = Frame()
                frame.message.data = json.dumps(dict(label="rtvi-ai", type="client-ready", id="1",
                                                     data={"version": "2.3.0"}))
                socket.send_bytes(frame.SerializeToString())
                for _ in range(30):
                    reply = Frame.FromString(socket.receive_bytes())
                    if reply.HasField("audio"):
                        break
                self.assertTrue(reply.HasField("audio"))
        [(llm_path, llm_body), (tts_path, tts_body)] = requests
        self.assertEqual(llm_path, "/v1/chat/completions")
        self.assertEqual(json.loads(llm_body)["model"], "local-chat")
        self.assertEqual(tts_path, "/v1/audio/speech")
        self.assertEqual(json.loads(tts_body)["voice"], "test")
