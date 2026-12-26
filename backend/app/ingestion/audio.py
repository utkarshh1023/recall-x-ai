"""Offline speech-to-text: Silero VAD -> Whisper -> optional speaker diarization, all via sherpa-onnx.

The model files are fetched once by scripts/download_models.py; no account or token is needed.
"""
import io
from functools import lru_cache

import numpy as np

from app.core.config import get_settings
from app.ingestion.types import IngestionError

RATE = 16000


def decode_audio(data: bytes) -> np.ndarray:
    import av
    limit = get_settings().max_audio_minutes * 60 * RATE
    parts, total = [], 0
    try:
        with av.open(io.BytesIO(data)) as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    parts.append(out.to_ndarray().reshape(-1))
                    total += parts[-1].size
                    if total > limit:
                        raise IngestionError(f"Recordings are limited to {get_settings().max_audio_minutes} minutes")
    except (av.error.FFmpegError, IndexError):
        raise IngestionError("The audio file could not be decoded") from None
    if not parts:
        raise IngestionError("The recording contains no audio")
    return np.concatenate(parts).astype(np.float32)


def _dir():
    d = get_settings().speech_model_dir
    if not (d / "whisper-encoder.onnx").exists():
        raise IngestionError("Speech models are not installed. Run: python scripts/download_models.py --speech")
    return d


@lru_cache
def _recogniser():
    import sherpa_onnx
    d = _dir()
    return sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=str(d / "whisper-encoder.onnx"), decoder=str(d / "whisper-decoder.onnx"),
        tokens=str(d / "whisper-tokens.txt"), num_threads=4)


@lru_cache
def _diariser():
    import sherpa_onnx as so
    d = _dir()
    if not (d / "speaker-segmentation.onnx").exists():
        return None
    return so.OfflineSpeakerDiarization(so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(d / "speaker-segmentation.onnx"))),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(d / "speaker-embedding.onnx")),
        clustering=so.FastClusteringConfig(num_clusters=-1, threshold=0.7),
        min_duration_on=0.3, min_duration_off=0.5))


def speech_segments(audio: np.ndarray):
    import sherpa_onnx
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(_dir() / "silero_vad.onnx")
    config.silero_vad.min_silence_duration = 0.4
    config.silero_vad.max_speech_duration = 25  # Whisper's window is 30 s
    config.sample_rate = RATE
    vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
    window = config.silero_vad.window_size
    for i in range(0, len(audio), window):
        chunk = audio[i:i + window]
        vad.accept_waveform(np.pad(chunk, (0, window - len(chunk))))
        while not vad.empty():
            yield vad.front.start, np.array(vad.front.samples)
            vad.pop()
    vad.flush()
    while not vad.empty():
        yield vad.front.start, np.array(vad.front.samples)
        vad.pop()


def transcribe(data: bytes, progress) -> tuple[list[dict], dict]:
    audio = decode_audio(data)
    recogniser = _recogniser()
    segments = []
    for start, samples in speech_segments(audio):
        stream = recogniser.create_stream()
        stream.accept_waveform(RATE, samples)
        recogniser.decode_stream(stream)
        if text := stream.result.text.strip():
            segments.append({"start": round(start / RATE, 2), "end": round((start + len(samples)) / RATE, 2),
                             "text": text})
        progress(0.8 * min(1, (start + len(samples)) / len(audio)))
    speakers = 0
    if segments and (diariser := _diariser()):
        turns = diariser.process(audio).sort_by_start_time()
        names: dict[int, str] = {}
        for seg in segments:
            overlap: dict[int, float] = {}
            for t in turns:
                shared = min(seg["end"], t.end) - max(seg["start"], t.start)
                if shared > 0:
                    overlap[t.speaker] = overlap.get(t.speaker, 0) + shared
            if overlap:
                best = max(overlap, key=overlap.get)
                seg["speaker"] = names.setdefault(best, f"Speaker {len(names) + 1}")
        speakers = len(names)
        if speakers < 2:  # a lone "Speaker 1:" label on every line is noise
            for seg in segments:
                seg.pop("speaker", None)
    progress(1.0)
    return segments, {"duration_seconds": round(len(audio) / RATE, 1), "speakers": speakers, "timestamped": True}
