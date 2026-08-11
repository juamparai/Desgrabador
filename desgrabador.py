import os
import sys
import threading
import tempfile
import tkinter as tk
from tkinter import messagebox, filedialog
from pathlib import Path

import av
from av import AudioResampler
import ctranslate2

from tkinterdnd2 import TkinterDnD, DND_FILES
from faster_whisper import WhisperModel
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH


AUDIO_EXTENSIONS = (
    ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".wma",
    ".aac", ".opus", ".webm", ".mp4", ".avi", ".mkv",
    ".mov", ".3gp", ".amr", ".alac", ".ape", ".wv", ".mpeg",
    ".tta", ".tak", ".dsf", ".dff", 
)

CHUNK_SECONDS = 25 * 60  # 25 minutes in seconds


def get_audio_duration(path: str) -> float:
    container = av.open(path)
    duration = float(container.duration) / 1_000_000  # microseconds to seconds
    container.close()
    return duration


def extract_audio_chunk(src_path: str, start_sec: float, end_sec: float, dst_path: str):
    container = av.open(src_path)
    out_container = av.open(dst_path, mode="w")

    out_stream = out_container.add_stream("pcm_s16le", rate=16000)
    out_stream.layout = "mono"

    resampler = AudioResampler(format="s16", layout="mono", rate=16000)

    stream = container.streams.audio[0]
    target_pts = int(start_sec / stream.time_base)
    container.seek(target_pts, stream=stream)

    for frame in container.decode(audio=0):
        if frame.pts is not None:
            frame_sec = float(frame.pts * stream.time_base)
        else:
            frame_sec = 0.0

        if frame_sec >= end_sec:
            break

        resampled = resampler.resample(frame)
        for rframe in resampled:
            out_container.mux(rframe)

    out_container.close()
    container.close()


class DesgrabadorApp:
    def __init__(self):
        self.root = TkinterDnD.Tk()
        self.root.title("Desgrabador")
        self.root.geometry("480x320")
        self.root.resizable(False, False)
        self.root.configure(bg="#1e1e2e")

        self.model = None
        self.processing = False

        self._build_ui()
        self.root.mainloop()

    def _build_ui(self):
        style = {"bg": "#1e1e2e", "fg": "#cdd6f4", "font": ("Segoe UI", 11)}

        self.title_label = tk.Label(
            self.root, text="Desgrabador de Audio",
            font=("Segoe UI", 16, "bold"), bg="#1e1e2e", fg="#89b4fa"
        )
        self.title_label.pack(pady=(20, 5))

        self.subtitle_label = tk.Label(
            self.root, text="Arrastra un archivo de audio aqui",
            **style
        )
        self.subtitle_label.pack(pady=(0, 15))

        self.drop_frame = tk.Frame(
            self.root, bg="#313244", highlightbackground="#585b70",
            highlightthickness=2, width=400, height=140
        )
        self.drop_frame.pack(padx=20, pady=5)
        self.drop_frame.pack_propagate(False)

        self.drop_label = tk.Label(
            self.drop_frame,
            text="\nSuelta tu archivo de audio aqui\n\n"
                 "MP3  |  WAV  |  M4A  |  OGG  |  FLAC  |  WMA  |  AAC  |  OPUS  |  MPEG",
            bg="#313244", fg="#a6adc8", font=("Segoe UI", 10),
            justify="center"
        )
        self.drop_label.pack(expand=True)

        self.drop_frame.drop_target_register(DND_FILES)
        self.drop_frame.dnd_bind("<<Drop>>", self._on_drop)
        self.root.drop_target_register(DND_FILES)
        self.root.dnd_bind("<<Drop>>", self._on_drop)

        self.status_label = tk.Label(
            self.root, text="Listo", bg="#1e1e2e", fg="#a6e3a1",
            font=("Segoe UI", 11)
        )
        self.status_label.pack(pady=(10, 2))

        self.progress_frame = tk.Frame(self.root, bg="#1e1e2e")
        self.progress_frame.pack(pady=(0, 10))

        self.progress_bg = tk.Canvas(
            self.progress_frame, width=360, height=12,
            bg="#313244", highlightthickness=0
        )
        self.progress_bg.pack()

        self.progress_bar = self.progress_bg.create_rectangle(0, 0, 0, 12, fill="#89b4fa", outline="")

        self.select_btn = tk.Button(
            self.root, text="O selecciona un archivo",
            command=self._select_file, bg="#45475a", fg="#cdd6f4",
            font=("Segoe UI", 9), relief="flat", cursor="hand2",
            activebackground="#585b70", activeforeground="#cdd6f4",
            bd=0, padx=12, pady=4
        )
        self.select_btn.pack(pady=(0, 10))

    def _on_drop(self, event):
        if self.processing:
            messagebox.showwarning("En progreso", "Ya hay un archivo en proceso.")
            return

        raw = event.data.strip()
        if raw.startswith("{") and raw.endswith("}"):
            raw = raw[1:-1]

        path = Path(raw)
        if not path.exists():
            messagebox.showerror("Error", "Archivo no encontrado.")
            return

        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            messagebox.showerror(
                "Formato no soportado",
                f"Extension '{path.suffix}' no soportada.\n\n"
                f"Soportados: {', '.join(AUDIO_EXTENSIONS)}"
            )
            return

        self._process_file(path)

    def _select_file(self):
        if self.processing:
            return

        exts = " ".join(f"*{e}" for e in AUDIO_EXTENSIONS)
        path = filedialog.askopenfilename(
            title="Seleccionar archivo de audio",
            filetypes=[("Audio", exts), ("Todos los archivos", "*.*")]
        )
        if path:
            self._process_file(Path(path))

    def _process_file(self, audio_path: Path):
        self.processing = True
        self.select_btn.config(state="disabled")
        self._set_status("Procesando...", "#f9e2af")
        self._set_progress(0)
        threading.Thread(target=self._run, args=(audio_path,), daemon=True).start()

    def _run(self, audio_path: Path):
        try:
            out_path = audio_path.with_suffix(".docx")
            if out_path.exists():
                self.root.after(0, self._prompt_overwrite, out_path, audio_path)
                return

            self._do_transcribe(audio_path, out_path)
        except Exception as e:
            self.processing = False
            self.root.after(
                0, lambda: self.select_btn.config(state="normal")
            )
            self._set_status("Error", "#f38ba8")
            self.root.after(0, messagebox.showerror, "Error", str(e))

    def _prompt_overwrite(self, out_path: Path, audio_path: Path):
        answer = messagebox.askyesno(
            "Sobrescribir",
            f"Ya existe:\n{out_path.name}\n\n¿Deseas sobrescribirlo?"
        )
        if answer:
            threading.Thread(
                target=self._do_transcribe, args=(audio_path, out_path),
                daemon=True
            ).start()
        else:
            self.processing = False
            self.select_btn.config(state="normal")
            self._set_status("Cancelado", "#f38ba8")

    def _do_transcribe(self, audio_path: Path, out_path: Path):
        try:
            self._set_status("Cargando modelo...", "#f9e2af")
            self._set_progress(5)
            if self.model is None:
                model_dir = Path(sys.executable).parent / "faster-whisper-large-v3" if getattr(sys, 'frozen', False) else Path(__file__).parent / "faster-whisper-large-v3"
                if not model_dir.exists():
                    raise FileNotFoundError(
                        "Directorio del modelo no encontrado.\n"
                        "Ejecuta 'git lfs pull' en la carpeta faster-whisper-large-v3/"
                    )
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
                compute_type = "float16" if device == "cuda" else "int8"
                device_label = "GPU" if device == "cuda" else "CPU"
                self._set_status(f"Cargando modelo ({device_label})...", "#f9e2af")
                self.model = WhisperModel(
                    str(model_dir), device=device, compute_type=compute_type
                )

            self._set_status("Convirtiendo audio...", "#f9e2af")
            self._set_progress(15)
            segments = self._split_and_transcribe(audio_path)

            self._set_status("Generando documento...", "#f9e2af")
            self._set_progress(90)
            self._save_docx(segments, out_path)

            self._set_progress(100)
            self._set_status(f"Listo: {out_path.name}", "#a6e3a1")
            self.root.after(
                0, messagebox.showinfo, "Completado",
                f"Transcripcion guardada en:\n{out_path}"
            )
        except Exception as e:
            self._set_status("Error", "#f38ba8")
            self.root.after(0, messagebox.showerror, "Error", str(e))
        finally:
            self.processing = False
            self.root.after(
                0, lambda: self.select_btn.config(state="normal")
            )

    def _split_and_transcribe(self, audio_path: Path) -> list[dict]:
        duration = get_audio_duration(str(audio_path))

        if duration <= CHUNK_SECONDS:
            return self._transcribe_chunk_direct(audio_path)

        chunks_info = []
        start = 0.0
        while start < duration:
            end = min(start + CHUNK_SECONDS, duration)
            chunks_info.append((start, end))
            start = end

        all_segments = []
        for i, (start, end) in enumerate(chunks_info):
            self._set_status(
                f"Transcribiendo parte {i+1}/{len(chunks_info)}...",
                "#f9e2af"
            )
            progress = 15 + (70 * i / len(chunks_info))
            self._set_progress(progress)

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = tmp.name

            try:
                extract_audio_chunk(str(audio_path), start, end, tmp_path)
                segs = self._transcribe_chunk_file(tmp_path)
                for s in segs:
                    all_segments.append({
                        "start": s["start"] + start,
                        "end": s["end"] + start,
                        "text": s["text"],
                    })
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)

        return all_segments

    def _transcribe_chunk_direct(self, audio_path: Path) -> list[dict]:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            extract_audio_chunk(str(audio_path), 0, 999999, tmp_path)
            return self._transcribe_chunk_file(tmp_path)
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def _transcribe_chunk_file(self, wav_path: str) -> list[dict]:
        segments_iter, info = self.model.transcribe(
            wav_path,
            beam_size=5,
            language="es",
            vad_filter=True,
            condition_on_previous_text=False,
        )
        results = []
        for seg in segments_iter:
            results.append({
                "start": seg.start,
                "end": seg.end,
                "text": seg.text.strip(),
            })
        return results

    def _save_docx(self, segments: list[dict], out_path: Path):
        doc = Document()

        style = doc.styles["Normal"]
        style.font.name = "Calibri"
        style.font.size = Pt(11)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.15

        title = doc.add_heading(out_path.stem, level=1)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER

        doc.add_paragraph("")

        for seg in segments:
            doc.add_paragraph(seg["text"])

        doc.save(str(out_path))

    def _set_status(self, text: str, color: str = "#cdd6f4"):
        self.root.after(
            0, lambda: self.status_label.config(text=text, fg=color)
        )

    def _set_progress(self, pct: float):
        width = 360 * pct / 100.0
        self.root.after(
            0, lambda: self.progress_bg.coords(self.progress_bar, 0, 0, width, 12)
        )


if __name__ == "__main__":
    DesgrabadorApp()
