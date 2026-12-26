"""Download models once, so the app can run offline afterwards.

python scripts/download_models.py            embedding + reranking models (about 220 MB, Hugging Face)
python scripts/download_models.py --speech   speech-to-text and speaker models (about 235 MB, GitHub)
"""
import argparse
import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# archive path -> (sha256, {member or None: file name in models/speech})
SPEECH = {
    "asr-models/silero_vad.onnx": (
        "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6", {None: "silero_vad.onnx"}),
    "asr-models/sherpa-onnx-whisper-base.tar.bz2": (
        "911b2083efd7c0dca2ac3b358b75222660dc09fb716d64fbfc417ba6c99ff3de", {
            "sherpa-onnx-whisper-base/base-encoder.int8.onnx": "whisper-encoder.onnx",
            "sherpa-onnx-whisper-base/base-decoder.int8.onnx": "whisper-decoder.onnx",
            "sherpa-onnx-whisper-base/base-tokens.txt": "whisper-tokens.txt"}),
    "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2": (
        "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488", {
            "sherpa-onnx-pyannote-segmentation-3-0/model.onnx": "speaker-segmentation.onnx"}),
    # "recongition" is the spelling of the upstream release tag.
    "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx": (
        "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b", {None: "speaker-embedding.onnx"})}


def speech(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for path, (expected, members) in SPEECH.items():
        if all((target / name).exists() for name in members.values()):
            print("present ", path)
            continue
        print("fetching", path, flush=True)
        with urllib.request.urlopen(BASE + path, timeout=120) as response:  # noqa: S310 - fixed https address
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            sys.exit(f"Checksum mismatch for {path}. The file was not installed.")
        if None in members:
            (target / members[None]).write_bytes(data)
            continue
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|bz2") as archive:
            for item in archive:  # one pass: bzip2 cannot seek
                if item.name in members:
                    (target / members[item.name]).write_bytes(archive.extractfile(item).read())
    print("Speech models are in", target)


def neural() -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    from app.cli import warmup
    warmup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--speech", action="store_true")
    parser.add_argument("--target", type=Path, default=ROOT / "models" / "speech")
    args = parser.parse_args()
    speech(args.target) if args.speech else neural()
