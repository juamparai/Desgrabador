import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from tkinter import scrolledtext

from tkinterdnd2 import DND_FILES, TkinterDnD

from transcriber import transcribe_audio


class DesgrabadorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Desgrabador - Whisper medium (español)")
        self.root.geometry("620x540")
        self.root.minsize(500, 420)

        self.busy = False
        self.messages = queue.Queue()

        container = tk.Frame(root, padx=12, pady=12)
        container.pack(fill="both", expand=True)

        self.dropzone = tk.Label(
            container,
            text=(
                "Arrastrá un archivo de audio acá\n\n"
                "mp3, wav, m4a, aac, ogg, flac, opus, wma,\n"
                "mp4, mov, mkv, avi, webm, ...\n\n"
                "Los audios de más de 20 minutos se fraccionan solos."
            ),
            bg="#e8eef7",
            relief="solid",
            bd=2,
            padx=10,
            pady=24,
            justify="center",
            font=("Segoe UI", 11),
        )
        self.dropzone.pack(fill="x")
        self.dropzone.drop_target_register(DND_FILES)
        self.dropzone.dnd_bind("<<Drop>>", self.on_drop)
        self.dropzone.dnd_bind("<<DropEnter>>", self.on_drop_enter)
        self.dropzone.dnd_bind("<<DropLeave>>", self.on_drop_leave)

        self.status_var = tk.StringVar(value="Listo.")
        tk.Label(container, textvariable=self.status_var, anchor="w", font=("Segoe UI", 10)).pack(
            fill="x", pady=(10, 4)
        )

        self.log = scrolledtext.ScrolledText(container, height=10, state="disabled", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)

        self.root.after(100, self.drain)

    def on_drop_enter(self, _event):
        self.dropzone.config(bg="#cfe3f7")

    def on_drop_leave(self, _event):
        self.dropzone.config(bg="#e8eef7")

    def on_drop(self, event):
        files = self.root.tk.splitlist(event.data)
        if not files:
            return
        if self.busy:
            self.log_msg("Ignorado: ya hay un archivo en proceso.")
            return
        path = files[0]
        if len(files) > 1:
            self.log_msg(f"Se ignoran {len(files) - 1} archivo(s) extra; solo se procesa el primero.")
        if not os.path.isfile(path):
            self.log_msg(f"No existe el archivo: {path}")
            return
        self.busy = True
        self.status_var.set("Procesando...")
        self.log_msg(f"Archivo recibido: {os.path.basename(path)}")
        threading.Thread(target=self.worker, args=(path,), daemon=True).start()

    def worker(self, path):
        try:
            out_path, count = transcribe_audio(
                path,
                status=lambda msg: self.messages.put(("status", msg)),
                chunk_done=lambda i, t: self.messages.put(("chunk", i, t)),
            )
            self.messages.put(("done", out_path, count))
        except Exception:
            self.messages.put(("error", traceback.format_exc()))

    def drain(self):
        try:
            while True:
                msg = self.messages.get_nowait()
                kind = msg[0]
                if kind == "status":
                    self.log_msg(msg[1])
                elif kind == "chunk":
                    self.log_msg(f"Fragmento {msg[1]}/{msg[2]} transcrito.")
                elif kind == "done":
                    self.status_var.set("Listo.")
                    self.log_msg(f"DOCX generado: {msg[1]}")
                    self.busy = False
                elif kind == "error":
                    self.status_var.set("Error.")
                    self.log_msg("ERROR:\n" + msg[1])
                    self.busy = False
        except queue.Empty:
            pass
        self.root.after(100, self.drain)

    def log_msg(self, message):
        stamp = time.strftime("[%H:%M:%S] ")
        self.log.config(state="normal")
        self.log.insert("end", stamp + str(message) + "\n")
        self.log.see("end")
        self.log.config(state="disabled")


def run_cli(path):
    def status(msg):
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

    out_path, count = transcribe_audio(path, status=status, chunk_done=lambda i, t: status(f"Fragmento {i}/{t} listo"))
    print(f"Listo: {out_path} ({count} párrafos)", flush=True)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--cli":
        try:
            run_cli(sys.argv[2])
        except Exception:
            traceback.print_exc()
            sys.exit(1)
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if getattr(sys, "stderr", None) is None:
        sys.stderr = open(os.devnull, "w")
    root = TkinterDnD.Tk()
    DesgrabadorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
