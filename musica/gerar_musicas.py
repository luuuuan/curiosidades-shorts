"""Gera trilhas de fundo originais (sem direitos autorais de terceiros) por síntese."""
import subprocess, sys
import numpy as np

SR = 44100
rng = np.random.default_rng(7)

def nota(n):  # n = semitons a partir de A4
    return 440.0 * 2 ** (n / 12)

def env(t, a, r, dur):
    e = np.minimum(1, t / a) if a > 0 else np.ones_like(t)
    return e * np.clip((dur - t) / r, 0, 1)

def lowpass(x, fc):
    a = np.exp(-2 * np.pi * fc / SR)
    y = np.empty_like(x); acc = 0.0
    # vetorizado por blocos: filtro IIR de 1 polo via scipy-free lfilter
    from numpy import frombuffer
    import math
    try:
        from scipy.signal import lfilter
        return lfilter([1 - a], [1, -a], x)
    except ImportError:
        for i, v in enumerate(x):
            acc = (1 - a) * v + a * acc; y[i] = acc
        return y

def faixa(nome, bpm, tom, prog, compassos=32, brilho=1800, arp=True, seed=0):
    r = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = 4 * beat
    total = compassos * bar
    N = int(total * SR)
    mix = np.zeros(N)
    t_all = np.arange(N) / SR
    acordes = {"I": [0, 4, 7], "ii": [2, 5, 9], "iii": [4, 7, 11], "IV": [5, 9, 12],
               "V": [7, 11, 14], "vi": [9, 12, 16]}
    for c in range(compassos):
        grau = prog[c % len(prog)]
        base = tom - 12 + 0  # oitava abaixo de A4
        notas = [base + i for i in acordes[grau]]
        ini = int(c * bar * SR); fim = min(N, int((c + 1) * bar * SR + 0.6 * SR))
        t = np.arange(fim - ini) / SR
        d = bar + 0.6
        # pad: 3 notas, cada uma com 2 osciladores levemente desafinados
        pad = np.zeros_like(t)
        for n in notas:
            f = nota(n)
            for det in (-0.12, 0.12):
                ff = f * 2 ** (det / 12)
                pad += np.sin(2 * np.pi * ff * t) + 0.3 * np.sin(2 * np.pi * 2 * ff * t)
        pad *= env(t, 0.5, 0.8, d) * 0.06
        mix[ini:fim] += pad[: fim - ini]
        # baixo
        fb = nota(notas[0] - 12)
        for b in range(2):
            bi = ini + int(b * 2 * beat * SR); bf = min(N, bi + int(2 * beat * SR))
            tb = np.arange(bf - bi) / SR
            mix[bi:bf] += 0.16 * np.sin(2 * np.pi * fb * tb) * env(tb, 0.01, 0.3, 2 * beat)
        # arpejo (pluck)
        if arp and c >= 2:
            padrao = [0, 1, 2, 1, 0, 2, 1, 2]
            for k in range(8):
                ai = ini + int(k * beat / 2 * SR); af = min(N, ai + int(0.6 * SR))
                ta = np.arange(af - ai) / SR
                f = nota(notas[padrao[k]] + 12)
                vel = 0.07 if k % 2 == 0 else 0.05
                mix[ai:af] += vel * (np.sin(2 * np.pi * f * ta) + 0.2 * np.sin(2 * np.pi * 3 * f * ta)) \
                    * np.exp(-ta * 7) * np.minimum(1, ta / 0.003)
    mix = lowpass(mix, brilho)
    # bateria leve (entra no compasso 4)
    for k in range(int(total / beat)):
        if k < 16:
            continue
        ti = int(k * beat * SR)
        if k % 2 == 0:  # bumbo
            L = int(0.25 * SR); tk = np.arange(min(L, N - ti)) / SR
            f = 50 + 90 * np.exp(-tk * 30)
            mix[ti:ti + len(tk)] += 0.22 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tk * 12)
        for h in (0, 0.5):  # chimbal
            hi = ti + int(h * beat * SR); L = int(0.05 * SR)
            if hi + L >= N:
                continue
            ru = r.standard_normal(L)
            ru = ru - lowpass(ru, 6000)
            mix[hi:hi + L] += 0.025 * ru * np.exp(-np.arange(L) / SR * 80)
    # fade de entrada/saída curtos pra emendar no loop
    fade = int(0.05 * SR)
    mix[:fade] *= np.linspace(0, 1, fade); mix[-fade:] *= np.linspace(1, 0, fade)
    mix /= np.max(np.abs(mix)) + 1e-9
    mix *= 0.8
    # estéreo simples: leve atraso no canal direito
    d = int(0.012 * SR)
    est = np.stack([mix, np.concatenate([np.zeros(d), mix[:-d]])], axis=1)
    pcm = (est * 32767).astype(np.int16).tobytes()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2",
                    "-i", "-", "-b:a", "160k", nome], input=pcm, check=True)
    print(nome, f"{total:.0f}s")

faixa("mundo_curioso_1_descoberta.mp3", 96, 3, ["I", "V", "vi", "IV"], seed=1)       # C maior
faixa("mundo_curioso_2_misterio.mp3", 84, 0, ["vi", "IV", "I", "V"], brilho=1300, seed=2)   # A menor-ish
faixa("mundo_curioso_3_espaco.mp3", 90, 5, ["I", "iii", "vi", "IV"], brilho=1500, seed=3)  # D
faixa("mundo_curioso_4_animado.mp3", 108, -2, ["I", "vi", "ii", "V"], brilho=2200, seed=4)  # G
