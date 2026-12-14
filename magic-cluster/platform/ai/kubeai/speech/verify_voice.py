"""Opt-in synthetic voice test for a disposable loopback-only Pipecat lab."""
import io
import json
import os
import threading
import time
import wave
from contextlib import contextmanager

import numpy as np
from openai import APIStatusError, OpenAI
from pipecat.frames.protobufs.frames_pb2 import Frame
from websockets.sync.client import connect

BASE = "http://127.0.0.1:4000/v1"
QUESTION = "Welche Farbe hat eine reife Banane?"
FLOW = """initial_node: welcome
nodes:
  welcome:
    role_message: Du bist ein hilfreicher deutscher Assistent. Beantworte Benutzerfragen sachlich und direkt in einem einzigen kurzen deutschen Satz. Wiederhole die Begrüßung nie.
    task_messages:
      - role: developer
        content: Begrüße den Anrufer einmalig mit Hallo.
"""


def downsample(pcm):
    x = np.frombuffer(pcm, dtype="<i2").astype("float64")
    assert len(x) > 2500 and np.abs(x).max() > 100 and not pcm.startswith(b"RIFF")
    return np.interp(np.arange(0, len(x), 1.5), np.arange(len(x)), x).astype("<i2").tobytes()


def transcribe(client, model, sample):
    file = io.BytesIO()
    with wave.open(file, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        stream.writeframes(sample)
    file.seek(0)
    return client.audio.transcriptions.create(
        model=model, file=("speech.wav", file, "audio/wav"), language="de", response_format="json"
    ).text.lower()


@contextmanager
def forbidden():
    try:
        yield
    except APIStatusError as error:
        assert error.status_code == 403
    else:
        raise AssertionError("Chat-only key can call an audio operation")


def receive(sock):
    samples = bytearray()
    events = set()
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        frame = Frame.FromString(sock.recv(timeout=48))
        if frame.HasField("audio"):
            assert frame.audio.sample_rate == 24000
            samples.extend(frame.audio.audio)
        if frame.HasField("message"):
            event = json.loads(frame.message.data)["type"]
            events.add(event)
            if event == "bot-stopped-speaking" and samples:
                return bytes(samples), events
    raise TimeoutError("Missing complete voice response")


def dialogue(sample):
    with connect("ws://127.0.0.1:18081/voice", origin="https://127.0.0.1:18081",
                 open_timeout=10, close_timeout=3) as sock:
        msg = Frame()
        msg.message.data = json.dumps(dict(label="rtvi-ai", type="client-ready", id="1",
                                           data={"version": "2.3.0"}))
        sock.send(msg.SerializeToString())
        greeting, _ = receive(sock)
        downsample(greeting)
        time.sleep(0.8)
        signal = bytes(9600) + sample + bytes(48000)
        for i in range(0, len(signal), 640):
            frame = Frame()
            frame.audio.audio = signal[i:i + 640].ljust(640, b"\0")
            frame.audio.sample_rate = 16000
            frame.audio.num_channels = 1
            sock.send(frame.SerializeToString())
            time.sleep(0.020)
        answer, events = receive(sock)
        assert answer != greeting and {"user-transcription", "bot-transcription"} <= events
        return downsample(answer)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so test assertions remain active")
    settings = json.loads(os.environ["SETTINGS"])
    assert settings["sttService"] == settings["ttsService"] == "litellm"
    assert settings["language"] == "de"
    chat, stt, tts = (settings[key] for key in ("model", "sttModel", "ttsModel"))
    assert len({chat, stt, tts}) == 3
    client = OpenAI(api_key=os.environ["LITELLM_API_KEY"], base_url=BASE, max_retries=0, timeout=60)
    restricted = OpenAI(api_key=os.environ["TEST_CHAT_ONLY_KEY"], base_url=BASE, max_retries=0, timeout=60)
    for connection in (client, restricted):
        reply = connection.chat.completions.create(
            model=chat, messages=[{"role": "user", "content": "Antworte nur mit: Hallo"}], max_tokens=80
        )
        assert reply.choices[0].message.content.strip()
    params = dict(input=QUESTION, voice=settings["voice"], response_format="pcm")
    sample = downsample(client.audio.speech.create(model=tts, **params).content)
    words = transcribe(client, stt, sample)
    assert "farbe" in words and "banane" in words
    for target in (chat, tts):
        with forbidden():
            restricted.audio.speech.create(model=target, **params)
    for target in (chat, stt):
        with forbidden():
            transcribe(restricted, target, sample)
    print("Chat, synthesis, recognition and key isolation passed")

    # The shipped application loads its flow from the environment at import time.
    os.environ["SETTINGS"] = json.dumps(dict(settings, flow=FLOW))
    import server
    import uvicorn
    server.llm_url = BASE
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=18081, log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            if web.started:
                break
            time.sleep(0.1)
        assert web.started
        answer = dialogue(sample)
        assert "gelb" in transcribe(client, stt, answer)
        print("Pipecat /voice: spoken question, reply and audio verification passed")
    finally:
        web.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    main()
