"""
Desktop Pomodoro Timer with White Noise
Python + tkinter, single file, zero external dependencies.
"""
import tkinter as tk
from tkinter import ttk
import wave
import struct
import random
import math
import tempfile
import os
import sys
import winsound


# ── White Noise Generator & Player ──────────────────────────────────────────

class WhiteNoise:
    SAMPLE_RATE = 44100
    DURATION = 3  # seconds per loop
    BITS = 16
    CHANNELS = 1

    def __init__(self):
        self._playing = False
        self._noise_type = "white"
        self._volume = 0.5
        self._temp_dir = tempfile.mkdtemp(prefix="pomodoro_")
        self._files = {}

    def _generate_white(self):
        n = self.SAMPLE_RATE * self.DURATION
        samples = [random.uniform(-1, 1) for _ in range(n)]
        return samples

    def _generate_pink(self):
        """Voss-McCartney algorithm for pink noise (1/f spectrum)."""
        n = self.SAMPLE_RATE * self.DURATION
        octaves = 7
        samples = [0.0] * n
        for octave in range(octaves):
            step = 1 << octave
            values = [random.uniform(-1, 1) for _ in range((n // step) + 2)]
            for i in range(n):
                idx = i // step
                frac = (i % step) / step
                samples[i] += values[idx] * (1 - frac) + values[idx + 1] * frac
        max_val = max(abs(s) for s in samples) or 1.0
        return [s / max_val for s in samples]

    def _generate_brown(self):
        """Brown noise (1/f^2 spectrum) via cumulative sum."""
        n = self.SAMPLE_RATE * self.DURATION
        samples = []
        acc = 0.0
        for _ in range(n):
            acc += random.uniform(-1, 1)
            acc *= 0.99  # prevent drift
            samples.append(acc)
        max_val = max(abs(s) for s in samples) or 1.0
        return [s / max_val for s in samples]

    def _samples_to_wav(self, samples):
        max_int = 2 ** (self.BITS - 1) - 1
        amplitude = int(max_int * self._volume)
        raw = b""
        for s in samples:
            raw += struct.pack("<h", int(s * amplitude))
        return raw

    def _write_wav(self, noise_type):
        if noise_type == "white":
            samples = self._generate_white()
        elif noise_type == "pink":
            samples = self._generate_pink()
        else:
            samples = self._generate_brown()

        raw_data = self._samples_to_wav(samples)
        path = os.path.join(self._temp_dir, f"{noise_type}.wav")

        with wave.open(path, "w") as wf:
            wf.setnchannels(self.CHANNELS)
            wf.setsampwidth(self.BITS // 8)
            wf.setframerate(self.SAMPLE_RATE)
            wf.writeframes(raw_data)
        return path

    def _get_file(self, noise_type):
        if noise_type not in self._files:
            self._files[noise_type] = self._write_wav(noise_type)
        return self._files[noise_type]

    def set_volume(self, vol):
        """vol: 0.0 ~ 1.0"""
        self._volume = max(0.0, min(1.0, vol))
        self._files.clear()  # regenerate on next play
        if self._playing:
            self.stop()
            self.play()

    def set_type(self, noise_type):
        self._noise_type = noise_type
        if self._playing:
            self.stop()
            self.play()

    def play(self):
        path = self._get_file(self._noise_type)
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT)
        self._playing = True

    def stop(self):
        winsound.PlaySound(None, winsound.SND_PURGE)
        self._playing = False

    def toggle(self):
        if self._playing:
            self.stop()
        else:
            self.play()

    @property
    def playing(self):
        return self._playing

    @property
    def noise_type(self):
        return self._noise_type

    def cleanup(self):
        self.stop()
        for path in self._files.values():
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(self._temp_dir)
        except OSError:
            pass


# ── Timer Logic ─────────────────────────────────────────────────────────────

WORK_SEC = 25 * 60
SHORT_BREAK_SEC = 5 * 60
LONG_BREAK_SEC = 15 * 60
SESSIONS_BEFORE_LONG = 4


class Timer:
    def __init__(self):
        self.mode = "work"          # work | short_break | long_break
        self.total_sec = WORK_SEC
        self.remaining = WORK_SEC
        self.running = False
        self.cycle_sessions = 0     # sessions completed in current 4-session cycle
        self.daily_total = 0        # total completed work sessions today
        self._on_tick = None
        self._on_finish = None
        self._on_mode_change = None

    def set_callbacks(self, on_tick=None, on_finish=None, on_mode_change=None):
        self._on_tick = on_tick
        self._on_finish = on_finish
        self._on_mode_change = on_mode_change

    def start(self):
        self.running = True

    def pause(self):
        self.running = False

    def reset(self):
        self.running = False
        self.mode = "work"
        self.total_sec = WORK_SEC
        self.remaining = WORK_SEC
        self.cycle_sessions = 0
        if self._on_tick:
            self._on_tick()

    def tick(self):
        """Called every second. Returns True if still active."""
        if not self.running:
            return True
        self.remaining -= 1
        if self._on_tick:
            self._on_tick()
        if self.remaining <= 0:
            self._finish()
        return True

    def _finish(self):
        self.running = False
        if self.mode == "work":
            self.cycle_sessions += 1
            self.daily_total += 1
            if self.cycle_sessions >= SESSIONS_BEFORE_LONG:
                self.mode = "long_break"
                self.total_sec = LONG_BREAK_SEC
                self.cycle_sessions = 0
            else:
                self.mode = "short_break"
                self.total_sec = SHORT_BREAK_SEC
        else:
            self.mode = "work"
            self.total_sec = WORK_SEC

        self.remaining = self.total_sec
        if self._on_mode_change:
            self._on_mode_change(self.mode)
        if self._on_finish:
            self._on_finish(self.mode)
        if self._on_tick:
            self._on_tick()

    def fmt_time(self):
        m = self.remaining // 60
        s = self.remaining % 60
        return f"{m:02d}:{s:02d}"

    def progress(self):
        return self.remaining / self.total_sec if self.total_sec > 0 else 1.0


MODE_LABELS = {
    "work": "Focus Time",
    "short_break": "Short Break",
    "long_break": "Long Break",
}


# ── Main Application ────────────────────────────────────────────────────────

class PomodoroApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Pomodoro Timer")
        self._place_window(420, 600)
        self.root.resizable(False, False)
        self.root.configure(bg="#1a1a2e")

        self.timer = Timer()
        self.noise = WhiteNoise()
        self._after_id = None

        self.timer.set_callbacks(
            on_finish=self._on_timer_finish,
            on_mode_change=self._on_mode_switch)

        self._build_ui()
        self._sync_ui()

        self._bg_image = None
        self._bg_label = None
        self._set_background()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _place_window(self, w, h):
        """Center on screen so the window is not off-screen on multi-monitor setups."""
        self.root.geometry(f"{w}x{h}")
        self.root.update_idletasks()
        sw = max(self.root.winfo_screenwidth(), w)
        sh = max(self.root.winfo_screenheight(), h)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _set_background(self):
        """Set the window background image."""
        img_path = r"D:\AI\first-cc\bg.gif"
        if not os.path.exists(img_path):
            return
        try:
            self._bg_image = tk.PhotoImage(file=img_path)
            self._bg_label = tk.Label(self.root, image=self._bg_image, bg="#1a1a2e")
            self._bg_label.place(x=0, y=0, relwidth=1, relheight=1)
            self._bg_label.lower()
        except Exception:
            pass

    # ── UI Construction ─────────────────────────────────────────────────

    def _build_ui(self):
        self._build_title()
        self._build_ring()
        self._build_mode_label()
        self._build_buttons()
        self._build_session_dots()
        self._build_noise_panel()

    def _build_title(self):
        frm = tk.Frame(self.root, bg="#1a1a2e")
        frm.pack(pady=(20, 10))
        tk.Label(frm, text="Pomodoro", font=("Segoe UI", 20, "bold"),
                 fg="#e94560", bg="#1a1a2e").pack()

    def _build_ring(self):
        self.canvas = tk.Canvas(self.root, width=280, height=280,
                                bg="#1a1a2e", highlightthickness=0)
        self.canvas.pack(pady=10)

        # Background ring (must use create_arc — create_oval does not support -style)
        self.canvas.create_arc(
            30, 30, 250, 250, outline="#16213e", width=12,
            style="arc", start=90, extent=-359)
        # Progress ring (drawn on top)
        self._ring_id = self.canvas.create_arc(
            30, 30, 250, 250, outline="#e94560", width=12,
            style="arc", start=90, extent=-359)

        # Time text centered on canvas
        self._time_text = self.canvas.create_text(
            140, 140, text="25:00", font=("Segoe UI", 44, "bold"),
            fill="#eee", anchor="center")

    def _build_mode_label(self):
        self._mode_label = tk.Label(self.root, text="Focus Time",
                                     font=("Segoe UI", 13),
                                     fg="#888", bg="#1a1a2e")
        self._mode_label.pack(pady=(0, 15))

    def _build_buttons(self):
        frm = tk.Frame(self.root, bg="#1a1a2e")
        frm.pack(pady=5)

        btn_style = {"font": ("Segoe UI", 12, "bold"), "width": 10,
                     "border": 0, "cursor": "hand2"}

        self._start_btn = tk.Button(frm, text="Start", command=self._on_start,
                                    bg="#e94560", fg="white", **btn_style)
        self._start_btn.pack(side="left", padx=8)

        self._reset_btn = tk.Button(frm, text="Reset", command=self._on_reset,
                                    bg="#0f3460", fg="white", **btn_style)
        self._reset_btn.pack(side="left", padx=8)

    def _build_session_dots(self):
        frm = tk.Frame(self.root, bg="#1a1a2e")
        frm.pack(pady=15)

        tk.Label(frm, text="Cycle:", font=("Segoe UI", 10),
                 fg="#888", bg="#1a1a2e").pack(side="left", padx=(0, 8))

        self._dot_labels = []
        for i in range(SESSIONS_BEFORE_LONG):
            lbl = tk.Label(frm, text="○", font=("Segoe UI", 14),
                           fg="#333", bg="#1a1a2e")
            lbl.pack(side="left", padx=2)
            self._dot_labels.append(lbl)

        self._daily_label = tk.Label(
            frm, text="Today: 0", font=("Segoe UI", 11),
            fg="#ccc", bg="#1a1a2e")
        self._daily_label.pack(side="left", padx=(16, 0))

    def _build_noise_panel(self):
        frm = tk.Frame(self.root, bg="#16213e", padx=15, pady=12)
        frm.pack(pady=20, padx=30, fill="x")

        tk.Label(frm, text="White Noise", font=("Segoe UI", 10, "bold"),
                 fg="#ccc", bg="#16213e").pack(anchor="w")

        row = tk.Frame(frm, bg="#16213e")
        row.pack(fill="x", pady=(8, 0))

        self._noise_var = tk.StringVar(value="White Noise")
        opts = {"white": "White Noise", "pink": "Pink Noise", "brown": "Brown Noise"}
        self._noise_menu = ttk.Combobox(row, textvariable=self._noise_var,
                                         values=list(opts.values()),
                                         state="readonly", width=14)
        self._noise_menu.pack(side="left")
        self._noise_menu.bind("<<ComboboxSelected>>", self._on_noise_type_change)

        self._play_btn = tk.Button(row, text="▶", command=self._on_noise_toggle,
                                    font=("Segoe UI", 10), width=3,
                                    bg="#0f3460", fg="white", border=0,
                                    cursor="hand2")
        self._play_btn.pack(side="left", padx=8)

        # Volume
        self._vol_var = tk.DoubleVar(value=0.5)
        self._vol_scale = tk.Scale(
            frm, from_=100, to=0, orient="horizontal",
            variable=self._vol_var, command=self._on_volume_change,
            bg="#16213e", fg="#ccc", troughcolor="#0f3460",
            highlightthickness=0, length=200, showvalue=False)
        self._vol_scale.pack(fill="x", pady=(4, 0))

    # ── Callbacks ─────────────────────────────────────────────────────

    def _on_timer_finish(self, mode):
        self._play_alarm()
        self._show_notification(mode)

    def _on_mode_switch(self, mode):
        pass  # UI sync happens on next tick

    def _play_alarm(self):
        """Generate and play a short chime."""
        path = os.path.join(self.noise._temp_dir, "_alarm.wav")
        if not os.path.exists(path):
            rate = 22050
            dur = 0.6
            n = int(rate * dur)
            samples = []
            for i in range(n):
                t = i / rate
                # Two-tone chime: E5 + C6 fading out
                env = max(0, 1.0 - t / dur)
                val = 0.4 * math.sin(2 * math.pi * 659.25 * t) * env
                val += 0.3 * math.sin(2 * math.pi * 1046.5 * t) * env
                samples.append(val)
            raw = b"".join(struct.pack("<h", int(s * 32767)) for s in samples)
            with wave.open(path, "w") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(rate)
                wf.writeframes(raw)

        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)

    def _show_notification(self, mode):
        labels = {"work": "Time for Focus!", "short_break": "Short Break!",
                  "long_break": "Long Break!"}
        msg = labels.get(mode, "Time's up!")

        popup = tk.Toplevel(self.root)
        popup.title("Pomodoro")
        popup.geometry("280x120")
        popup.configure(bg="#1a1a2e")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        # Center on screen
        popup.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() - 280) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - 120) // 2
        popup.geometry(f"+{x}+{y}")

        tk.Label(popup, text="⏰", font=("Segoe UI", 28),
                 bg="#1a1a2e").pack(pady=(16, 0))
        tk.Label(popup, text=msg, font=("Segoe UI", 14, "bold"),
                 fg="#e94560", bg="#1a1a2e").pack()
        tk.Button(popup, text="OK", command=popup.destroy,
                  font=("Segoe UI", 10), width=10,
                  bg="#e94560", fg="white", border=0,
                  cursor="hand2").pack(pady=(8, 0))

        # Auto-close after 5 seconds
        popup.after(5000, popup.destroy)

    # ── Actions ────────────────────────────────────────────────────────

    def _on_start(self):
        if self.timer.running:
            self.timer.pause()
            self._start_btn.config(text="Start", bg="#e94560")
        else:
            self.timer.start()
            self._start_btn.config(text="Pause", bg="#f39c12")
            if self._after_id is None:
                self._tick()

    def _on_reset(self):
        self.timer.reset()
        self._start_btn.config(text="Start", bg="#e94560")
        if self._after_id:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self._sync_ui()

    def _on_noise_toggle(self):
        self.noise.toggle()
        if self.noise.playing:
            self._play_btn.config(text="⏸", bg="#e94560")
        else:
            self._play_btn.config(text="▶", bg="#0f3460")

    def _on_noise_type_change(self, event):
        val_map = {"White Noise": "white", "Pink Noise": "pink", "Brown Noise": "brown"}
        nt = val_map.get(self._noise_var.get(), "white")
        self.noise.set_type(nt)

    def _on_volume_change(self, val):
        self.noise.set_volume(float(val) / 100.0)

    def _on_close(self):
        if self._after_id:
            self.root.after_cancel(self._after_id)
        self.noise.cleanup()
        self.root.destroy()

    # ── Tick loop ───────────────────────────────────────────────────────

    def _tick(self):
        self.timer.tick()
        self._sync_ui()
        if self.timer.running:
            self._after_id = self.root.after(1000, self._tick)
        else:
            self._after_id = None

    # ── Sync UI to timer state ──────────────────────────────────────────

    def _sync_ui(self):
        # Time text
        self.canvas.itemconfig(self._time_text, text=self.timer.fmt_time())

        # Ring color & progress
        colors = {"work": "#e94560", "short_break": "#2ecc71", "long_break": "#3498db"}
        color = colors.get(self.timer.mode, "#e94560")
        progress = self.timer.progress()
        extent = int(-progress * 359)
        self.canvas.itemconfig(self._ring_id, outline=color, extent=extent)

        # Mode label
        self._mode_label.config(
            text=MODE_LABELS.get(self.timer.mode, ""),
            fg=color)

        # Session dots & count
        for i, lbl in enumerate(self._dot_labels):
            if i < self.timer.cycle_sessions:
                lbl.config(text="●", fg=color)
            else:
                lbl.config(text="○", fg="#444")

        self._daily_label.config(text=f"Today: {self.timer.daily_total}")


def _looks_like_windowsapps_python_stub():
    """True when sys.executable is ...\\Microsoft\\WindowsApps\\python.exe (Store alias)."""
    if sys.platform != "win32":
        return False
    parent = os.path.basename(os.path.dirname(os.path.normpath(sys.executable)))
    return parent.casefold() == "windowsapps"


if __name__ == "__main__":
    print(
        "Pomodoro: opening GUI window (this terminal stays idle until you close the app).",
        flush=True,
    )
    if _looks_like_windowsapps_python_stub():
        print(
            "\n[提示] 当前用的仍是 Microsoft\\WindowsApps\\python.exe（商店占位），"
            "PATH 里它比 Anaconda 更靠前。\n"
            "请任选其一：① 打开「Anaconda Prompt」再运行本脚本；② 在 Cursor 里 "
            "Ctrl+Shift+P → Python: Select Interpreter → 选带 conda 的路径；\n"
            "③ 直接用 Anaconda 里的 python.exe 全路径运行；④ 设置 → 应用执行别名 → "
            "关闭 python.exe / python3.exe，让 PATH 里的 conda 优先生效。\n",
            flush=True,
        )
    try:
        app = PomodoroApp()
        app.root.update()
        app.root.deiconify()
        app.root.lift()
        app.root.attributes("-topmost", True)
        app.root.after(250, lambda: app.root.attributes("-topmost", False))
        try:
            app.root.focus_force()
        except tk.TclError:
            pass
        app.root.mainloop()
    except Exception:
        import traceback

        print("\n启动失败（请把下面完整报错发出来）：", flush=True)
        traceback.print_exc()
        sys.exit(1)
