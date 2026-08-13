import os
import sys
import threading
from pathlib import Path

import av
import numpy as np

try:
    from faster_whisper.utils import download_model
except ImportError:
    download_model = None
from faster_whisper import WhisperModel
from huggingface_hub import HfApi, snapshot_download

SAMPLE_RATE = 16000
CHUNK_SECONDS = float(os.environ.get("DESGRABADOR_CHUNK_SECONDS", "1200"))
OVERLAP_SECONDS = 2.0
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_SECONDS)
OVERLAP_SAMPLES = int(SAMPLE_RATE * OVERLAP_SECONDS)
BATCH_SAMPLES = CHUNK_SAMPLES + OVERLAP_SAMPLES
OVERLAP_DROP_SECONDS = OVERLAP_SECONDS - 0.25

MODEL_REPO = "Systran/faster-whisper-medium"
MODEL_TOTAL_BYTES = 1_576_000_000
MODEL_FILES = ("config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.txt", "model.bin")

_model = None
_model_lock = threading.Lock()


def model_dir():
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            base = Path(sys.executable).resolve().parents[3]
        else:
            base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / "modelos"


def _model_total_bytes(repo_id):
    try:
        info = HfApi().model_info(repo_id, files_metadata=True)
        sizes = [f.size for f in info.siblings if f.size]
        if sizes:
            return sum(sizes)
    except Exception:
        pass
    return MODEL_TOTAL_BYTES


def _model_bytes_on_disk(root):
    total = 0
    try:
        for entry in root.iterdir():
            name = entry.name
            if name in MODEL_FILES:
                total += entry.stat().st_size
            elif name.endswith(".incomplete"):
                total += entry.stat().st_size
    except OSError:
        pass
    return total


def _watch_download(root, total_bytes, status, stop_event):
    last_pct = -1
    while not stop_event.is_set():
        pct = int(_model_bytes_on_disk(root) * 100 / total_bytes) if total_bytes else 0
        if pct != last_pct:
            last_pct = pct
            status(f"Descargando modelo... {pct}%")
        if (root / "model.bin").exists():
            break
        stop_event.wait(0.25)


def get_model(status=None):
    global _model
    with _model_lock:
        if _model is not None:
            return _model
        status = status or (lambda msg: None)
        root = model_dir()
        root.mkdir(parents=True, exist_ok=True)
        model_path = str(root)
        if download_model is not None:
            status("Descargando modelo Whisper medium (~1.5 GB, solo la primera vez)...")
            total_bytes = _model_total_bytes(MODEL_REPO)
            stop_event = threading.Event()
            watcher = threading.Thread(
                target=_watch_download,
                args=(root, total_bytes, status, stop_event),
                daemon=True,
            )
            watcher.start()
            try:
                snapshot_download(
                    MODEL_REPO,
                    local_dir=str(root),
                    allow_patterns=[
                        "config.json",
                        "preprocessor_config.json",
                        "model.bin",
                        "tokenizer.json",
                        "vocabulary.*",
                    ],
                )
            finally:
                stop_event.set()
        else:
            model_path = "medium"
            status("Descargando/abriendo modelo Whisper medium...")
        status("Cargando el modelo en memoria (CPU, int8)...")
        _model = WhisperModel(
            model_path,
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
            download_root=str(root),
        )
        status("Modelo listo.")
        return _model


def _iter_chunks(path):
    try:
        container = av.open(str(path))
    except Exception as exc:
        raise ValueError(f"No se pudo abrir el archivo ({exc}). Formato no soportado o archivo corrupto.") from exc

    stream = next((s for s in container.streams if s.type == "audio"), None)
    if stream is None:
        container.close()
        raise ValueError("El archivo no contiene pista de audio.")

    total = None
    if stream.duration:
        total = int(float(stream.duration * stream.time_base) // CHUNK_SECONDS) + 1
    elif container.duration:
        total = int(float(container.duration * av.time_base) // CHUNK_SECONDS) + 1

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    blocks = []
    count = 0
    index = 0

    def push(frame):
        nonlocal blocks, count, index
        data = frame.to_ndarray().reshape(-1).astype(np.float32) / 32768.0
        blocks.append(data)
        count += data.shape[0]
        while count >= BATCH_SAMPLES:
            pending = np.concatenate(blocks)
            piece = np.ascontiguousarray(pending[:BATCH_SAMPLES])
            keep = np.ascontiguousarray(pending[BATCH_SAMPLES - OVERLAP_SAMPLES:])
            blocks = [keep]
            count = keep.shape[0]
            yield index, piece, total
            index += 1

    try:
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                yield from push(out)
        for out in resampler.resample(None):
            yield from push(out)
    finally:
        container.close()

    if blocks:
        yield index, np.ascontiguousarray(np.concatenate(blocks)), total


def _unique_docx_path(path):
    base = path.with_suffix(".docx")
    if not base.exists():
        return base
    for n in range(1, 1000):
        candidate = path.parent / f"{path.stem} ({n}).docx"
        if not candidate.exists():
            return candidate
    raise RuntimeError("No se pudo generar un nombre unico para el .docx")


def _save_docx(texts, out_path):
    from docx import Document

    doc = Document()
    for text in texts:
        doc.add_paragraph(text)
    doc.save(str(out_path))


def transcribe_audio(path, status=None, chunk_done=None):
    path = Path(path)
    status = status or (lambda msg: None)
    chunk_done = chunk_done or (lambda i, t: None)
    model = get_model(status)

    status("Decodificando audio...")
    texts = []
    for index, piece, total in _iter_chunks(path):
        status(f"Transcribiendo fragmento {index + 1}/{total or '?'} ...")
        segments, _info = model.transcribe(piece, language="es")
        if index > 0:
            segments = [s for s in segments if s.start >= OVERLAP_DROP_SECONDS]
        for segment in segments:
            text = segment.text.strip()
            if text:
                texts.append(text)
        chunk_done(index + 1, total)

    out_path = _unique_docx_path(path)
    status("Guardando el documento .docx...")
    _save_docx(texts, out_path)
    status(f"Terminado: {out_path.name} ({len(texts)} parrafos)")
    return out_path, len(texts)
