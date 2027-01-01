"""Morse code: sends characters (for practice mode) and reads them back from an envelope."""
import math

import numpy as np

CODE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", ".": ".-.-.-", ",": "--..--", "?": "..--..", "/": "-..-.", "=": "-...-",
    "+": ".-.-.", "-": "-....-", "@": ".--.-.", ":": "---...", "Ä": ".-.-", "Ö": "---.", "Ü": "..--",
}
LETTER = {v: k for k, v in CODE.items()}


class Keyer:
    """Envelope (0 to 1) of an endlessly repeated text at arbitrary points in time."""

    def __init__(self, text, wpm=15.0, pause=12):
        unit = 1.2 / wpm
        t, x, y = 0.0, [0.0], [0.0]
        ramp = 0.004                                        # soft edges, otherwise it clicks
        for w, word in enumerate(text.upper().split()):
            t += 7 * unit if w else 0
            for c, letter in enumerate(ch for ch in word if ch in CODE):
                t += 3 * unit if c else 0
                for s, sign in enumerate(CODE[letter]):
                    t += unit if s else 0
                    length = unit if sign == "." else 3 * unit
                    x += [t, t + ramp, t + length, t + length + ramp]
                    y += [0.0, 1.0, 1.0, 0.0]
                    t += length
        self.period = t + pause * unit
        self.x, self.y = np.array(x + [self.period]), np.array(y + [0.0])

    def __call__(self, t):
        return np.interp(t % self.period, self.x, self.y)


class MorseDecoder:
    """Reads Morse code from an envelope with a fixed sample rate (about 1 kHz).

    The decoder finds speed and level by itself. Until it knows the speed it holds back the characters.
    """

    def __init__(self, rate=1000.0):
        self.ms = 1000.0 / rate
        self.reset()

    def reset(self):
        self.unit = 80.0                                    # length of a dot in ms (15 words per minute)
        self.sure = False
        self.smooth = self.noise = None
        self.peak = 0.0
        self.on = False
        self.length = 0.0                                   # duration of the current section
        self.runs = []                                      # finished sections: [on, duration]
        self.marks, self.gaps = [], []
        self.sign = ""
        self.spaced = True

    @property
    def wpm(self):
        return 1200.0 / self.unit if self.sure else None

    def feed(self, envelope):
        """Takes in new values and returns newly decoded text."""
        a = np.asarray(envelope, float)
        if not len(a):
            return ""
        if self.noise is None:
            self.noise = float(np.median(a)) + 1e-12
            self.smooth = self.noise
        k = 1 - math.exp(-self.ms / min(12.0, self.unit / 8))
        fade = math.exp(-self.ms / 4000)
        text = ""
        smooth, noise, peak = self.smooth, self.noise, self.peak
        for x in a.tolist():
            smooth += (x - smooth) * k
            level = max(2.2 * noise, 0.5 * (noise + peak))
            if self.on:
                peak += (smooth - peak) * 0.03 if smooth > 0.6 * peak else 0.0
                change = smooth < 0.88 * level
            else:
                noise += (min(smooth, 3 * noise) - noise) * (self.ms / 600)
                peak *= fade
                change = smooth > 1.12 * level
            self.length += self.ms
            if change:
                if not self.on:
                    peak = max(peak, smooth)
                text += self._switch()
        self.smooth, self.noise, self.peak = smooth, noise, peak
        return text + self._idle()

    def _switch(self):
        length, self.length = self.length, 0.0
        if length < max(6.0, 0.3 * self.unit) and self.runs:   # dropout: belongs to the section before it
            state, before = self.runs.pop()
            self.on, self.length = state, before + length
            return ""
        self.runs.append((self.on, length))
        self.on = not self.on
        # The last section may still merge with the next one; the one before it is settled
        if len(self.runs) < 2:
            return ""
        state, length = self.runs[-2]
        (self.marks if state else self.gaps).append(length)
        del self.marks[:-24], self.gaps[:-24]
        self._estimate()
        if not self.sure:
            return ""
        ready, self.runs = self.runs[:-1], self.runs[-1:]
        return "".join(self._read(*r) for r in ready)

    def _estimate(self):
        """Length of a dot from short and long marks; dashes are three times as long as dots."""
        m = sorted(self.marks)
        if len(m) < 5:
            return
        low, high = m[len(m) // 10], m[-1 - len(m) // 10]
        if high > 1.8 * low:
            split = math.sqrt(low * high)
            short, long = [x for x in m if x < split], [x for x in m if x >= split]
            self.unit = (sum(short) + sum(long)) / (len(short) + 3 * len(long))
            self.sure = True
        elif len(m) >= 10 and len(self.gaps) >= 6:          # only dots or only dashes: compare the gaps
            g = sorted(self.gaps)
            gap, mean = g[len(g) // 4], sum(m) / len(m)
            self.unit = mean if mean < 1.8 * gap else mean / 3
            self.sure = True

    def _read(self, on, length):
        if on:
            self.sign += "." if length < 2 * self.unit else "-"
            self.spaced = False
            return ""
        return self._pause(length)

    def _pause(self, length):
        text = ""
        if length > 2 * self.unit and self.sign:
            text = LETTER.get(self.sign, "*")
            self.sign = ""
        if length > 5 * self.unit and not self.spaced:
            text += " "
            self.spaced = True
        return text

    def _idle(self):
        """Long pause at the end: releases everything held back without waiting for the next character."""
        if self.on or self.length < 5 * self.unit or not self.runs:
            return ""
        for state, length in self.runs[-1:]:
            (self.marks if state else self.gaps).append(length)
        self._estimate()
        if not self.sure:
            return ""
        text = "".join(self._read(*r) for r in self.runs) + self._pause(self.length)
        self.runs = []
        return text
