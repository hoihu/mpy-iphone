# The Sound app: an interactive synth demo using the `alsa` C module.
# Features a live oscilloscope visualizer, 8 tappable pentatonic synth pads
# and CHORD / MELODY buttons, at the system volume. MIC switches
# the scope to the bottom microphone's live waveform, with a level meter for
# each of the three built-in microphones. REC starts and stops the background
# recorder (recorder.py: the bottom microphone to a WAV file on /data, which
# keeps running out of sight and with the display off) and PLAY plays the
# newest recording back on the speaker, normalized and scaled by the volume.
APP = {"title": "Sound", "color": 0xE879F9}
ICON = """
tile F39BFF 7C2AD6
box 17 39 9 22 4.5 FFFFFF
box 31.2 27 9 46 4.5 FFFFFF
box 45.5 18 9 64 4.5 FFFFFF
box 59.8 31 9 38 4.5 FFFFFF
box 74 40 9 20 4.5 FFFFFF
"""

import math
import os
import struct
import time

import appkit

try:
    import mic
    import recorder
except ImportError:
    mic = None
    recorder = None

try:
    import alsa
except ImportError:
    alsa = None

W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x060A14
BG_BOT = 0x0E182B
CARD = 0x131B2B
CARD_HI = 0x22304A
LINE = 0x222D42
FG = 0xF0F4FA
DIM = 0x7E8CA4
ACCENT = 0x4FB3FF
GOOD = 0x3DDC84
WARN = 0xFFB020

REC_RATE = 48000

PADS = (
    ("C4", 261.63, 0xFF5A5F),
    ("D4", 293.66, 0xFF8A3D),
    ("E4", 329.63, 0xFFB020),
    ("G4", 392.00, 0x3DDC84),
    ("A4", 440.00, 0x2DD4BF),
    ("C5", 523.25, 0x4FB3FF),
    ("D5", 587.33, 0x818CF8),
    ("E5", 659.25, 0xE879F9),
)


# The scope at rest shows a ripple of this amplitude and then stands still,
# so the idle page needs no frames. A value just above it makes tick() draw
# that resting ripple once more (after a recording, the microphone, a clip).
WAVE_REST = 0.04
WAVE_SETTLE = 0.041


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.pcm = None
        self.status = "tap a pad"
        self.sysvol = 0.5      # the system volume, 0..1
        self.vol = 0.25        # and what it means for a tone: half of it
        self.moved = False     # the last tick() drew
        self.active_pad = -1
        self.active_until = 0
        self.wave_freq = 440.0
        self.wave_amp = WAVE_REST
        self.phase = 0.0
        self._pad_rects = []
        self._btn_rects = []
        self.mic = None        # mic.Mic while the MIC button is on
        self.mic_scale = 400   # scope full scale in sample units (auto-ranging)
        self.mode = None       # None, "rec" (background recorder) or "play"
        self.rec_file = None   # the recording PLAY plays
        self.rec_peak = 1      # its peak, in sample units
        self.rec_poll = 0      # ticks_ms of the last look at the recorder
        self.play_f = None
        self.play_buf = bytearray(REC_RATE // 10 * 2)
        self.play_pos = 0      # samples played
        self.play_gain = 1.0
        if recorder is not None:
            if recorder.running():
                self.mode = "rec"   # the app restarted during a recording
                self.status = "REC"
            else:
                self.rec_file = recorder.latest()
                self.rec_peak = 0   # unknown: measured when PLAY is tapped
        # The PCM is opened by the first note and closed by close(): holding
        # it open keeps the speaker amp and audio clocks powered.

    def _open_pcm(self):
        if alsa is None:
            self.status = "no alsa module"
            return
        try:
            os.stat("/dev/snd/pcmC0D0p")
        except OSError:
            self.status = "no /dev/snd"
            return
        try:
            self.pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=48000, channels=2)
            self.status = "ALSA ready"
        except OSError as e:
            self.pcm = None
            self.status = "err %s" % e

    def open(self):
        self.draw_chrome()
        self.subscribe("volume", self.on_volume)

    works = True

    @property
    def doing(self):
        return "Recording" if self.mode == "rec" and recorder.running() else None

    def rest(self):
        if self.mode == "rec":
            self._rec_toggle()

    def leave(self):
        self.close()

    def wait_ms(self):
        if self.moved:
            return 40
        return 1000 if self.idle else 100

    def draw_chrome(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        fb.text("Sound Synth", MARGIN, 28, FG, 1, None, "sans_lg")
        self._draw_status()
        # Oscilloscope card
        fb.rrect(MARGIN, 102, W - 2 * MARGIN, 210, 24, CARD_HI)
        fb.rrect(MARGIN + 1, 103, W - 2 * MARGIN - 2, 208, 23, 0x090E1A)
        self._draw_wave()
        # 2x4 synth pads
        self._pad_rects = []
        pw = (W - 2 * MARGIN - 20) // 2
        ph = 152
        y0 = 336
        for i, (label, freq, col) in enumerate(PADS):
            r, c = divmod(i, 2)
            x = MARGIN + c * (pw + 20)
            y = y0 + r * (ph + 18)
            self._pad_rects.append((x, y, pw, ph))
            self._draw_pad(i)
        # Bottom action buttons (CHORD / MELODY / VOL)
        by = y0 + 4 * (ph + 18) + 14
        bw = (W - 2 * MARGIN - 40) // 3
        self._btn_rects = [
            ("CHORD", MARGIN, by, bw, 76, ACCENT),
            ("MELODY", MARGIN + bw + 20, by, bw, 76, GOOD),
            ("MIC", MARGIN + 2 * (bw + 20), by, bw, 76, 0xFF5A5F),
        ]
        bw2 = (W - 2 * MARGIN - 20) // 2
        self._btn_rects += [
            ("REC", MARGIN, by + 94, bw2, 76, 0xFF5A5F),
            ("PLAY", MARGIN + bw2 + 20, by + 94, bw2, 76, WARN),
        ]
        for i in range(len(self._btn_rects)):
            self._draw_btn(i)
        self._draw_vol()

    def _draw_btn(self, i):
        fb = self.fb
        name, x, y, w, h, col = self._btn_rects[i]
        lit = ((name == "MIC" and self.mic is not None)
               or (name == "REC" and self.mode == "rec")
               or (name == "PLAY" and self.mode == "play"))
        fb.rrect(x, y, w, h, 20, col)
        fb.rrect(x + 2, y + 2, w - 4, h - 4, 18, col if lit else CARD)
        tw, th = fb.measure(name, "sans")
        fb.text(name, x + (w - tw) // 2, y + (h - th) // 2, BG_TOP if lit else FG, 1, None, "sans")

    def _draw_status(self):
        fb = self.fb
        col = GOOD if (self.pcm or self.mic is not None) else WARN
        tw, _ = fb.measure(self.status, "mono")
        bw = tw + 24
        fb.rect(W - MARGIN - 260, 30, 260, 40, BG_TOP)
        fb.rrect(W - MARGIN - bw, 30, bw, 38, 12, CARD)
        fb.text(self.status, W - MARGIN - bw + 12, 35, col, 1, None, "mono")

    def _draw_vol(self):
        fb = self.fb
        fb.rect(MARGIN, H - 104, W - 2 * MARGIN, 38, BG_BOT)
        if self.mic is not None:
            return  # the row shows the microphone meters instead
        txt = "Volume: %d%%  (Vol +/- buttons)" % int(round(self.sysvol * 100))
        tw, _ = fb.measure(txt, "sans")
        fb.text(txt, (W - tw) // 2, H - 100, DIM, 1, None, "sans")

    def _draw_pad(self, idx):
        fb = self.fb
        label, freq, col = PADS[idx]
        x, y, w, h = self._pad_rects[idx]
        lit = (idx == self.active_pad)
        fb.rrect(x, y, w, h, 22, col if lit else CARD_HI)
        fb.rrect(x + 3, y + 3, w - 6, h - 6, 19, col if lit else CARD)
        fg = BG_TOP if lit else FG
        sub = BG_TOP if lit else DIM
        tw, _ = fb.measure(label, "sans_lg")
        fb.text(label, x + (w - tw) // 2, y + 30, fg, 1, None, "sans_lg")
        ftxt = "%d Hz" % int(round(freq))
        fw, _ = fb.measure(ftxt, "mono")
        fb.text(ftxt, x + (w - fw) // 2, y + 92, sub, 1, None, "mono")

    def _draw_wave(self):
        fb = self.fb
        x0, y0, w, h = MARGIN + 14, 118, W - 2 * MARGIN - 28, 178
        fb.rect(x0, y0, w, h, 0x090E1A)
        mid = y0 + h // 2
        fb.rect(x0, mid, w, 1, LINE)
        col = PADS[self.active_pad][2] if self.active_pad >= 0 else ACCENT
        amp = self.wave_amp * (h * 0.38)
        cycles = 1.5 + (self.wave_freq - 220.0) / 140.0
        for px in range(0, w, 6):
            y = int(mid - math.sin(self.phase + px * cycles * 0.025) * amp)
            fb.rect(x0 + px, y - 3, 5, 6, col)

    def _draw_samples(self, buf, count, step, off, col):
        """Scope: count S16 samples of buf, step bytes apart from byte off.
        Returns the peak it drew."""
        fb = self.fb
        x0, y0, w, h = MARGIN + 14, 118, W - 2 * MARGIN - 28, 178
        fb.rect(x0, y0, w, h, 0x090E1A)
        mid = y0 + h // 2
        fb.rect(x0, mid, w, 1, LINE)
        half = h // 2 - 4
        peak = 0
        scale = self.mic_scale
        for px in range(0, w, 4):
            v = struct.unpack_from("<h", buf, (px * count // w) * step + off)[0]
            a = -v if v < 0 else v
            if a > peak:
                peak = a
            y = mid - v * half // scale
            if y < y0:
                y = y0
            elif y > y0 + h - 4:
                y = y0 + h - 4
            fb.rect(x0 + px, y - 2, 3, 4, col)
        # auto-range: jump up at once, come down slowly
        self.mic_scale = max(200, peak, scale * 9 // 10)
        return peak

    def _redraw_buttons(self):
        for i in range(len(self._btn_rects)):
            self._draw_btn(i)
        self._draw_status()
        self._draw_vol()

    def _rec_toggle(self):
        if recorder is None:
            self.status = "no recorder"
        elif self.mode == "rec":
            self._rec_stop()
        else:
            if self.mode == "play":
                self._play_stop()
            # the recorder process needs the microphones for itself
            self._mic_off()
            if mic is None or not mic.available():
                self.status = "no microphone"
            else:
                recorder.start()
                self.mode = "rec"
                self.rec_poll = 0
                self.status = "REC 0s"
        self._redraw_buttons()

    def _rec_stop(self):
        st = recorder.stop() or {}
        self.mode = None
        self.wave_amp = WAVE_SETTLE
        if st.get("state") == "done" and st.get("seconds", 0) > 0:
            self.rec_file = st["file"]
            self.rec_peak = int(st.get("peak", 0) * 32768)
            self.status = "saved %.1fs" % st["seconds"]
        else:
            self.status = st.get("error", "not recorded")[:18]

    def _rec_tick(self):
        """The recorder runs by itself; show its time and level. Returns
        True when it looked (twice a second), and may have drawn."""
        now = time.ticks_ms()
        if time.ticks_diff(now, self.rec_poll) < 500:
            return False
        self.rec_poll = now
        st = recorder.status() or {}
        if st.get("state") == "recording" and recorder.running():
            self.status = "REC %ds" % int(st.get("seconds", 0))
            # the scope pulses with the recording's peak so far
            self.wave_amp = max(self.wave_amp, min(1.0, 0.15 + st.get("peak", 0) * 6))
            self._draw_status()
        elif st.get("state") != "recording" or time.time() - st.get("updated", 0) > 3:
            # it stopped by itself: the time limit, an error, or it died
            self._rec_stop()
            self._redraw_buttons()
        return True

    def _measure_peak(self, path):
        """Peak of a WAV file from at most ~4000 samples spread over it."""
        peak = 1
        try:
            size = os.stat(path)[6] - 44
            step = max(2, (size // 4000) & ~1)
            with open(path, "rb") as f:
                pos = 44
                while pos + 2 <= 44 + size:
                    f.seek(pos)
                    v = struct.unpack("<h", f.read(2))[0]
                    if v < 0:
                        v = -v
                    if v > peak:
                        peak = v
                    pos += step
        except (OSError, ValueError):
            pass
        return peak

    def _play_toggle(self):
        if self.mode == "play":
            self._play_stop()
        elif self.mode == "rec":
            self.status = "stop REC first"
        elif not self.rec_file:
            self.status = "nothing recorded"
        else:
            # the microphones would only hear the speaker
            self._mic_off()
            try:
                self.play_f = open(self.rec_file, "rb")
                self.play_f.seek(44)
            except OSError:
                self.play_f = None
                self.status = "file is gone"
                self.rec_file = None
            if self.play_f and self.pcm is None:
                self._open_pcm()
            if self.play_f and self.pcm:
                if self.rec_peak <= 0:
                    self.rec_peak = self._measure_peak(self.rec_file)
                self._set_play_gain()
                self.play_pos = 0
                self.mode = "play"
                self.status = "PLAY 0s"
            elif self.play_f:
                self.play_f.close()
                self.play_f = None
        self._redraw_buttons()

    def _set_play_gain(self):
        # Bring the recording's peak near full scale, then apply the volume:
        # 0.25, the default, plays it at that level. At most 16x, so a
        # recording of a silent room does not become a roar.
        norm = min(16.0, 24000 / max(self.rec_peak, 1))
        self.play_gain = norm * self.vol / 0.25

    def _play_stop(self, drain=False):
        self.mode = None
        if self.play_f:
            self.play_f.close()
            self.play_f = None
        if self.pcm:
            try:
                # 100 ms of silence so the amplifier powers down without a pop
                self.pcm.write(bytes(REC_RATE // 10 * 4))
                if drain:
                    self.pcm.flush()
            except OSError:
                pass
        self.status = "tap a pad"
        self.wave_amp = WAVE_SETTLE

    def _play_tick(self):
        try:
            n = self.play_f.readinto(self.play_buf) // 2
        except OSError:
            n = 0
        if n <= 0:
            self._play_stop(True)
            self._redraw_buttons()
            return
        chunk = memoryview(self.play_buf)[:n * 2]
        try:
            self.pcm.write_mono(chunk, self.play_gain)
        except OSError as e:
            self._play_stop()
            self.status = "err %s" % e
            self._redraw_buttons()
            return
        self._draw_samples(chunk, n, 2, 0, WARN)
        before = self.play_pos
        self.play_pos += n
        if self.play_pos // REC_RATE != before // REC_RATE:
            self.status = "PLAY %ds" % (self.play_pos // REC_RATE)
            self._draw_status()

    def _mic_toggle(self):
        if self.mic is not None:
            self._mic_off()
        elif self.mode == "rec":
            self.status = "busy: recording"
            self._draw_status()
        elif mic is None or not mic.available():
            self.status = "no microphone"
            self._draw_status()
        else:
            try:
                self.mic = mic.Mic()
                self.mic_scale = 400
                self.status = "MIC live"
            except OSError as e:
                self.mic = None
                self.status = "err %s" % e
            self._draw_status()
        self._draw_btn(2)
        self._draw_vol()

    def _mic_off(self):
        if self.mic is not None:
            try:
                self.mic.close()
            except OSError:
                pass
            self.mic = None
            self.status = "tap a pad"
            self.wave_amp = WAVE_SETTLE

    def _mic_tick(self):
        """Scope: the bottom microphone. Meters: peak of all three, in dB."""
        fb = self.fb
        try:
            raw, got = self.mic.capture(30)
        except OSError as e:
            self._mic_off()
            self.status = "err %s" % e
            self._draw_status()
            self._draw_btn(2)
            self._draw_vol()
            return
        if got <= 0:
            return
        step = mic.BUS_SLOTS * 2
        off = mic.SLOTS["bottom"] * 2
        self._draw_samples(raw, got, step, off, 0xFF5A5F)
        # level meters, -72 dBFS .. -12 dBFS (a quiet room to a loud voice)
        mw = (W - 2 * MARGIN - 40) // 3
        my = H - 104
        for k, name in enumerate(mic.NAMES):
            o = mic.SLOTS[name] * 2
            pk = 1
            for i in range(0, got, 8):
                v = struct.unpack_from("<h", raw, i * step + o)[0]
                if v < 0:
                    v = -v
                if v > pk:
                    pk = v
            db = 20 * math.log10(pk / 32768)
            frac = min(1.0, max(0.0, (db + 72) / 60))
            mx = MARGIN + k * (mw + 20)
            fb.rrect(mx, my, mw, 38, 10, CARD)
            fill = int((mw - 8) * frac)
            if fill > 8:
                fb.rrect(mx + 4, my + 4, fill, 30, 8, GOOD if db < -18 else WARN)
            fb.text(name, mx + 12, my + 6, FG, 1, None, "mono")

    def close(self):
        """Release the speaker and the microphones (leaving the page, display
        off). A background recording keeps running."""
        if self.mode == "play":
            self._play_stop()
            self._redraw_buttons()
        if self.mic is not None:
            self._mic_off()
            self._redraw_buttons()
        if self.pcm:
            try:
                self.pcm.close()
            except OSError:
                pass
            self.pcm = None
            self.status = "tap a pad"
            self._draw_status()

    def on_volume(self, v):
        """The system volume changed (the "volume" topic)."""
        self.sysvol = v
        self.vol = 0.5 * v
        if self.mode == "play":
            self._set_play_gain()
        self._draw_vol()
        self.dirty = True

    def _play_note(self, idx, ms=180, drain=True):
        if self.pcm is None:
            self._open_pcm()
            self._draw_status()
        old = self.active_pad
        self.active_pad = idx
        self.active_until = time.ticks_add(time.ticks_ms(), ms + 120)
        self.wave_freq = PADS[idx][1]
        self.wave_amp = 1.0
        if old >= 0 and old != idx:
            self._draw_pad(old)
        self._draw_pad(idx)
        self._draw_wave()
        if self.pcm:
            try:
                self.pcm.tone(PADS[idx][1], ms, self.vol, drain)
            except OSError as e:
                self.status = "err %s" % e
                self._draw_status()

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        for i, (px, py, pw, ph) in enumerate(self._pad_rects):
            if px <= x <= px + pw and py <= y <= py + ph:
                self._play_note(i, 200, True)
                return
        for name, bx, by, bw, bh, _ in self._btn_rects:
            if bx <= x <= bx + bw and by <= y <= by + bh:
                if name == "MIC":
                    self._mic_toggle()
                    self._redraw_buttons()
                elif name == "REC":
                    self._rec_toggle()
                elif name == "PLAY":
                    self._play_toggle()
                elif name == "CHORD":
                    notes = (0, 2, 3, 5)
                    for k, idx in enumerate(notes):
                        self._play_note(idx, 140, k == len(notes) - 1)
                elif name == "MELODY":
                    seq = ((0, 140), (2, 140), (3, 140), (5, 200), (4, 140), (5, 260))
                    for k, (idx, dur) in enumerate(seq):
                        self._play_note(idx, dur, k == len(seq) - 1)
                return

    def tick(self):
        """Advance one frame. Returns False when nothing moved: the idle
        page stands still, and the shell then neither redraws nor hurries."""
        changed, self.dirty = self.dirty, False
        if self.active_pad >= 0:
            changed = True      # stay awake to put the pad's light out on time
            if time.ticks_diff(time.ticks_ms(), self.active_until) >= 0:
                old = self.active_pad
                self.active_pad = -1
                self._draw_pad(old)
        if self.mode == "rec" and self._rec_tick():
            changed = True
        if self.mode == "play":
            self._play_tick()
            changed = True
        elif self.mic is not None:
            self._mic_tick()
            changed = True
        elif self.wave_amp > WAVE_REST:
            self.phase += 0.35
            self.wave_amp = max(WAVE_REST, self.wave_amp * 0.88)
            self._draw_wave()
            changed = True
        self.moved = changed
        return changed

    @property
    def idle(self):
        """Nothing plays, records, listens or moves."""
        return (self.mode is None and self.mic is None and self.active_pad < 0
                and self.wave_amp <= WAVE_REST)
