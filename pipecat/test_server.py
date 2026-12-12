"""Run from pipecat/ with the service dependencies and a built static/ directory."""
import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pipecat.frames.protobufs.frames_pb2 import Frame
from starlette.websockets import WebSocketDisconnect

SETTINGS = dict(sttService="stt:8000", ttsService="tts:8001", language="de",
                model="local-chat", sttModel="whisper", voice="test")

with patch.dict(os.environ, SETTINGS=json.dumps(SETTINGS)):
    import server


class RecognitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_transcription(self):
        import httpx

        requests = []

        async def respond(client, request, **kwargs):
            requests.append((str(request.url), await request.aread()))
            return httpx.Response(200, json={"text": "Hallo"}, request=request)

        with patch.object(httpx.AsyncClient, "send", respond):
            result = await server.recognition()._transcribe(bytes(16000))
        self.assertEqual(result.text, "Hallo")
        url, data = requests[0]
        self.assertEqual(url, "http://stt.ai.svc.cluster.local:8000/v1/audio/transcriptions")
        self.assertIn(b"whisper", data)
        self.assertIn(b"\r\nde\r\n", data)


class SessionTests(unittest.TestCase):
    def test_origin_and_endpoint(self):
        with self.assertRaises(ValueError):
            server.endpoint("https://example.com")
        with TestClient(server.app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            for path in ("/", "/editor/"):
                self.assertEqual(client.get(path).status_code, 200)
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/voice", headers={"origin": "https://example.com"}):
                    self.fail("Cross-origin connection accepted")

    @patch.dict(os.environ, LITELLM_API_KEY="test")
    def test_session(self):
        import httpx

        requests = []

        async def respond(client, request, **kwargs):
            requests.append((str(request.url), json.loads(request.content)))
            if request.url.path.endswith("/chat/completions"):
                event = dict(id="test", object="chat.completion.chunk", model="local-chat", created=1,
                             choices=[dict(index=0, delta=dict(role="assistant", content="Hello."), finish_reason="stop")])
                return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                      text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n", request=request)
            return httpx.Response(200, content=bytes(4800), request=request)

        with patch.object(httpx.AsyncClient, "send", respond), TestClient(server.app) as client:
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
        self.assertEqual(requests[0][0], "http://litellm.ai.svc.cluster.local:4000/v1/chat/completions")
        self.assertEqual(requests[0][1]["model"], "local-chat")
        self.assertEqual(requests[1][0], "http://tts.ai.svc.cluster.local:8001/v1/audio/speech")
        self.assertEqual(requests[1][1]["voice"], "test")
