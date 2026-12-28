"""Install immutable, verified inference assets during build, never at request time."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile
import time
from urllib.request import urlopen

ROOT = Path("static/speech-v1")
PACKAGE = "https://registry.npmjs.org/@huggingface/transformers/-/transformers-3.8.1.tgz"
MODEL = "https://huggingface.co/Xenova/whisper-tiny/resolve/5332fcc35e32a33b86612b9a57a89be7906102b1/"
FILES = {
    "config.json": "2b2e4e519084e0ea028b19b153f95202735a971870d6844aa26e559edd292e94",
    "generation_config.json": "68ac791fcb4999461a313472125042934656240ba1cba7d1c2627fcbb19ac24c",
    "onnx/decoder_model_merged_quantized.onnx": "6c0c125986b007d2e3734bec84c18bda0152071b90b87fadac6d7764499927a0",
    "onnx/encoder_model_quantized.onnx": "fd9d995b9dcb0520f0dbf6cf68651af639fc385f594d9d876e69ca2802dc438e",
    "preprocessor_config.json": "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d",
    "tokenizer.json": "27fc476bfe7f17299480be2273fc0608e4d5a99aba2ab5dec5374b4482d1a566",
    "tokenizer_config.json": "2a4c4281cf9f51ac6ccc406fdc711a087afe6530f671fa7b80953edc498275ce",
}


def fetch(url, digest):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=100) as response:
                data = response.read(50000000)
            if sha256(data).hexdigest() != digest:
                raise ValueError("Unexpected speech asset digest")
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


if __name__ == "__main__":
    (ROOT / "whisper/onnx").mkdir(parents=True, exist_ok=True)
    package = fetch(PACKAGE, "207714c36765b87accfd9b7b0672c3505805af97140990e0d9f8ac6e3cd5471e")
    with tarfile.open(fileobj=BytesIO(package)) as archive:
        for name in ("transformers.min.js", "ort-wasm-simd-threaded.jsep.mjs", "ort-wasm-simd-threaded.jsep.wasm"):
            (ROOT / name).write_bytes(archive.extractfile("package/dist/" + name).read())
    for name, digest in FILES.items():
        (ROOT / "whisper" / name).write_bytes(fetch(MODEL + name, digest))
