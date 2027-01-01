"""Gera as trilhas de fundo do Mundo Curioso por síntese (originais, sem direitos de terceiros).

Seis estilos bem diferentes entre si (piano, lo-fi, cinematográfico, marimba, espacial e pop),
pra não parecer que todo vídeo usa a mesma música. Rodar: python gerar_musicas.py
"""
import subprocess

import numpy as np
from scipy.signal import lfilter

SR = 44100


def hz(n):  # n = semitons a partir do Lá 440
    return 440.0 * 2 ** (n / 12)


def passa_baixa(x, fc):
    a = np.exp(-2 * np.pi * fc / SR)
    return lfilter([1 - a], [1, -a], x)


def passa_alta(x, fc):
    return x - passa_baixa(x, fc)


def env_adsr(n, a=0.01, d=0.1, s=0.7, r=0.2, dur=None):
    t = np.arange(n) / SR
    dur = dur or n / SR
    e = np.where(t < a, t / max(a, 1e-4), np.where(t < a + d, 1 - (1 - s) * (t - a) / d, s))
    return e * np.clip((dur - t) / r, 0, 1)


def soma(mix, ini, som):
    i = int(ini * SR)
    if i >= len(mix):
        return
    f = min(len(mix), i + len(som))
    mix[i:f] += som[: f - i]


# ---------- instrumentos ----------
def piano(f, dur, vel=0.5):
    n = int((dur + 1.2) * SR); t = np.arange(n) / SR
    s = sum(np.sin(2 * np.pi * f * k * t) * (0.6 ** (k - 1)) * np.exp(-t * (1.5 + k)) for k in range(1, 6))
    return vel * s * np.minimum(1, t / 0.004)


def rhodes(f, dur, vel=0.4):
    n = int((dur + 0.6) * SR); t = np.arange(n) / SR
    mod = np.sin(2 * np.pi * f * t) * 1.2 * np.exp(-t * 3)
    s = np.sin(2 * np.pi * f * t + mod) * (1 + 0.25 * np.sin(2 * np.pi * 4.5 * t))
    return vel * s * env_adsr(n, 0.005, 0.3, 0.5, 0.4, dur + 0.6)


def pad(f, dur, vel=0.12, brilho=1.0):
    n = int((dur + 1.5) * SR); t = np.arange(n) / SR
    s = 0
    for det in (-0.08, 0.0, 0.08):
        ff = f * 2 ** (det / 12)
        s = s + np.sin(2 * np.pi * ff * t) + 0.35 * brilho * np.sin(2 * np.pi * 2 * ff * t) \
            + 0.15 * brilho * np.sin(2 * np.pi * 3 * ff * t)
    return vel * s * env_adsr(n, 0.8, 0.5, 0.8, 1.2, dur + 1.5)


def marimba(f, vel=0.5):
    n = int(0.9 * SR); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t) * np.exp(-t * 6) + 0.35 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-t * 25)
    return vel * s * np.minimum(1, t / 0.002)


def sino(f, vel=0.25):
    n = int(3 * SR); t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * dc) for r, a, dc in
            ((1, 1, 1.2), (2.76, 0.5, 2), (5.4, 0.25, 3.5)))
    return vel * s * np.minimum(1, t / 0.002)


def synth_baixo(f, dur, vel=0.35):
    n = int(dur * SR); t = np.arange(n) / SR
    s = 2 * ((f * t) % 1) - 1
    return vel * passa_baixa(s, 500) * env_adsr(n, 0.005, 0.08, 0.6, 0.05, dur)


def lead(f, dur, vel=0.18):
    n = int(dur * SR); t = np.arange(n) / SR
    s = np.sign(np.sin(2 * np.pi * f * t)) * 0.5 + np.sin(2 * np.pi * f * t)
    return vel * passa_baixa(s, 2500) * env_adsr(n, 0.01, 0.1, 0.6, 0.08, dur)


def bumbo(vel=0.6):
    n = int(0.3 * SR); t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t * 35)
    return vel * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 11)


def caixa(rng, vel=0.25, seco=False):
    n = int(0.2 * SR); t = np.arange(n) / SR
    ru = passa_alta(rng.standard_normal(n), 1500)
    corpo = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30)
    return vel * (ru * np.exp(-t * (40 if seco else 22)) * 0.6 + corpo * 0.5)


def chimbal(rng, vel=0.08, aberto=False):
    n = int((0.25 if aberto else 0.05) * SR); t = np.arange(n) / SR
    return vel * passa_alta(rng.standard_normal(n), 7000) * np.exp(-t * (12 if aberto else 90))


def tique(rng, vel=0.05):
    n = int(0.03 * SR); t = np.arange(n) / SR
    return vel * passa_alta(rng.standard_normal(n), 4000) * np.exp(-t * 150)


ACORDES = {"I": [0, 4, 7], "ii": [2, 5, 9], "iii": [4, 7, 11], "IV": [5, 9, 12], "V": [7, 11, 14],
           "vi": [9, 12, 16], "i": [0, 3, 7], "iv": [5, 8, 12], "VI": [8, 12, 15], "VII": [10, 14, 17],
           "III": [3, 7, 10], "Imaj7": [0, 4, 7, 11], "vi7": [9, 12, 16, 19], "ii7": [2, 5, 9, 12],
           "V7": [7, 11, 14, 17]}


def notas(tom, grau, oitava=0):
    return [tom + 12 * oitava + i for i in ACORDES[grau]]


# ---------- estilos ----------
def piano_suave(tom=3, bpm=78, comp=24, seed=1):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 2) * SR))
    prog = ["I", "vi", "IV", "V"]
    for c in range(comp):
        ns = notas(tom, prog[c % 4], -1)
        soma(mix, c * bar, piano(hz(ns[0] - 12), bar, 0.35))
        padrao = [0, 1, 2, 1, 2, 1, 0, 2]
        for k in range(8):
            soma(mix, c * bar + k * b / 2, piano(hz(ns[padrao[k]] + 12), b, 0.18 + 0.05 * (k % 2 == 0)))
        if c >= 8 and c % 2 == 0:  # melodia simples
            soma(mix, c * bar + 2 * b, piano(hz(ns[2] + 24), b * 1.5, 0.14))
    return passa_baixa(mix, 5000)


def lofi(tom=-2, bpm=84, comp=24, seed=2):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 2) * SR))
    prog = ["Imaj7", "vi7", "ii7", "V7"]
    swing = b * 0.18
    for c in range(comp):
        ns = notas(tom, prog[c % 4], -1)
        for n_ in ns:
            soma(mix, c * bar, rhodes(hz(n_), bar * 0.95, 0.12))
        soma(mix, c * bar, synth_baixo(hz(ns[0] - 12), b * 1.5, 0.3))
        soma(mix, c * bar + 2.5 * b, synth_baixo(hz(ns[0] - 12), b, 0.25))
        if c >= 2:
            for k in range(4):
                if k in (0, 2):
                    soma(mix, c * bar + k * b, bumbo(0.5))
                else:
                    soma(mix, c * bar + k * b, caixa(rng, 0.18))
                soma(mix, c * bar + k * b, chimbal(rng, 0.05))
                soma(mix, c * bar + k * b + b / 2 + swing, chimbal(rng, 0.035))
    mix = passa_baixa(mix, 3200)
    mix += 0.004 * passa_alta(rng.standard_normal(len(mix)), 3000)  # chiado de vinil
    return mix


def cinematico(tom=-5, bpm=100, comp=24, seed=3):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 2) * SR))
    prog = ["i", "VI", "III", "VII"]
    for c in range(comp):
        ns = notas(tom, prog[c % 4], -1)
        for n_ in ns:
            soma(mix, c * bar, pad(hz(n_), bar, 0.07, 0.6))
        for k in range(16):  # pulso de cordas em semicolcheias
            soma(mix, c * bar + k * b / 4, synth_baixo(hz(ns[0] - 12), b / 4 * 0.9, 0.12 + 0.06 * (k % 4 == 0)))
            soma(mix, c * bar + k * b / 4, tique(rng, 0.03))
        if c >= 8 and c % 4 == 0:
            soma(mix, c * bar, bumbo(0.7))
    return passa_baixa(mix, 4000)


def marimba_alegre(tom=5, bpm=112, comp=28, seed=4):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 2) * SR))
    prog = ["I", "IV", "vi", "V"]
    ritmo = [0, 0.75, 1.5, 2, 2.75, 3.5]
    for c in range(comp):
        ns = notas(tom, prog[c % 4], 0)
        for j, r in enumerate(ritmo):
            soma(mix, c * bar + r * b, marimba(hz(ns[j % 3] + (12 if j == 3 else 0)), 0.3))
        soma(mix, c * bar, marimba(hz(ns[0] - 12), 0.35))
        if c >= 4:
            for k in range(8):
                soma(mix, c * bar + k * b / 2, tique(rng, 0.03))
            soma(mix, c * bar + b, caixa(rng, 0.08, seco=True))
            soma(mix, c * bar + 3 * b, caixa(rng, 0.08, seco=True))
    return mix


def espacial(tom=0, bpm=70, comp=18, seed=5):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 3) * SR))
    prog = ["Imaj7", "IV", "vi7", "IV"]
    for c in range(comp):
        ns = notas(tom, prog[c % 4], -1)
        for n_ in ns:
            soma(mix, c * bar, pad(hz(n_), bar, 0.06, 0.4))
        for k in range(4):
            if rng.random() < 0.6:
                soma(mix, c * bar + k * b + rng.random() * 0.2, sino(hz(rng.choice(ns) + 24), 0.07))
    # eco simples
    d = int(0.38 * SR); eco = np.zeros_like(mix); eco[d:] = mix[:-d] * 0.35
    return passa_baixa(mix + eco, 3500)


def pop_animado(tom=-3, bpm=118, comp=32, seed=6):
    rng = np.random.default_rng(seed); b = 60 / bpm; bar = 4 * b
    mix = np.zeros(int((comp * bar + 2) * SR))
    prog = ["vi", "IV", "I", "V"]
    for c in range(comp):
        ns = notas(tom, prog[c % 4], -1)
        for n_ in ns:
            soma(mix, c * bar, pad(hz(n_ + 12), bar, 0.035, 1.0))
        for k in range(8):
            soma(mix, c * bar + k * b / 2, synth_baixo(hz(ns[0] - 12 + (12 if k % 2 else 0)), b / 2 * 0.8, 0.22))
        if c >= 4:
            for k in range(4):
                soma(mix, c * bar + k * b, bumbo(0.55))
                soma(mix, c * bar + k * b + b / 2, chimbal(rng, 0.06, aberto=True))
            soma(mix, c * bar + b, caixa(rng, 0.2)); soma(mix, c * bar + 3 * b, caixa(rng, 0.2))
        if c >= 12 and c % 2 == 0:
            for j, n_ in enumerate([ns[2] + 12, ns[1] + 12, ns[0] + 12, ns[1] + 12]):
                soma(mix, c * bar + j * b, lead(hz(n_), b * 0.9, 0.09))
    return passa_baixa(mix, 6000)


def salvar(nome, mix):
    fade = int(0.08 * SR)
    mix[:fade] *= np.linspace(0, 1, fade); mix[-fade:] *= np.linspace(1, 0, fade)
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.85
    d = int(0.011 * SR)
    est = np.stack([mix, np.concatenate([np.zeros(d), mix[:-d]])], axis=1)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-af", "loudnorm=I=-16:TP=-1.5", "-b:a", "160k", nome],
                   input=(est * 32767).astype(np.int16).tobytes(), check=True)
    print(nome, f"{len(mix) / SR:.0f}s")


if __name__ == "__main__":
    salvar("mc_piano_suave.mp3", piano_suave())
    salvar("mc_lofi.mp3", lofi())
    salvar("mc_cinematico.mp3", cinematico())
    salvar("mc_marimba.mp3", marimba_alegre())
    salvar("mc_espacial.mp3", espacial())
    salvar("mc_pop.mp3", pop_animado())
