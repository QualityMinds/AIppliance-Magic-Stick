import json
import os
import re
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import TTSAudioRawFrame, ErrorFrame
from pipecat.flows import Flow, FlowConfig, FlowManager
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker, PipelineParams
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair, LLMUserAggregatorParams,
)
from pipecat.serializers.protobuf import ProtobufFrameSerializer
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.workers.runner import WorkerRunner


class ConfiguredLanguageSTT(OpenAISTTService):
    """Keep the supplied tag instead of reducing recognized locales to base languages."""

    def language_to_service_language(self, language: Language) -> str:
        return language.value


class LocalSpeech(OpenAITTSService):
    """Pass the selected provider's voice ID through without remapping it."""

    async def run_tts(self, text, context_id):
        try:
            async with self._client.audio.speech.with_streaming_response.create(
                input=text, model=self._settings.model, voice=self._settings.voice, response_format="pcm"
            ) as response:
                async for data in response.iter_bytes(self.chunk_size):
                    if data:
                        yield TTSAudioRawFrame(data, self.sample_rate, 1, context_id=context_id)
        except Exception:
            yield ErrorFrame(error="Speech synthesis failed")


def endpoint(service):
    match = re.fullmatch(r"([a-z](?:[a-z0-9-]{0,61}[a-z0-9])?):([1-9][0-9]{0,4})", service)
    if not match or int(match[2]) > 65535:
        raise ValueError("Expected ai namespace service:port")
    name, port = match.groups()
    return f"http://{name}.ai.svc.cluster.local:{port}/v1"


settings = json.loads(os.environ["SETTINGS"])
llm_url = "http://litellm.ai.svc.cluster.local:4000/v1"
stt_url = None if settings["sttService"] == "litellm" else endpoint(settings["sttService"])
tts_url = None if settings["ttsService"] == "litellm" else endpoint(settings["ttsService"])
if settings["ttsService"] == "litellm" and not settings.get("ttsModel"):
    raise ValueError("A LiteLLM TTS model must be selected")
config = FlowConfig.from_yaml(settings.get("flow") or Path("example.yaml").read_text())
Flow(config, handlers={})
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"ready": True}


def speech_connection(service, direct_url):
    if service == "litellm":
        return {"api_key": os.environ["LITELLM_API_KEY"], "base_url": llm_url}
    # Never send the instance key to a directly configured service.
    return {"api_key": "local", "base_url": direct_url}


def recognition():
    return ConfiguredLanguageSTT(**speech_connection(settings["sttService"], stt_url), settings=ConfiguredLanguageSTT.Settings(
        model=settings["sttModel"], language=settings["language"]))


@app.websocket("/voice")
async def voice(socket: WebSocket):
    if socket.headers.get("origin") != "https://" + socket.headers["host"]:
        await socket.close(code=1008)
        return
    await socket.accept()
    transport = FastAPIWebsocketTransport(websocket=socket, params=FastAPIWebsocketParams(
        audio_in_enabled=True, audio_out_enabled=True, add_wav_header=False,
        serializer=ProtobufFrameSerializer(),
    ))
    stt = recognition()
    llm = OpenAILLMService(api_key=os.environ["LITELLM_API_KEY"],
                           base_url=llm_url,
                           settings=OpenAILLMService.Settings(model=settings["model"]))
    tts = LocalSpeech(**speech_connection(settings["ttsService"], tts_url), settings=OpenAITTSService.Settings(
        voice=settings["voice"], model=settings.get("ttsModel") or "tts-1"))
    pair = LLMContextAggregatorPair(LLMContext(), user_params=LLMUserAggregatorParams(
        vad_analyzer=SileroVADAnalyzer()))
    worker = PipelineWorker(Pipeline([
        transport.input(), stt, pair.user(), llm, tts, transport.output(), pair.assistant(),
    ]), params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000))
    flow = Flow(config, handlers={})
    manager = FlowManager(worker=worker, llm=llm, context_aggregator=pair,
                          global_functions=flow.global_functions)

    @worker.rtvi.event_handler("on_client_ready")
    async def ready(rtvi):
        await manager.initialize(flow.initial_node)

    @transport.event_handler("on_client_disconnected")
    async def disconnected(transport, client):
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()


app.mount("/", StaticFiles(directory="static", html=True))
