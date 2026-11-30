"""효과음 생성기 — 표준 라이브러리(wave, struct, math, random)만으로 assets/sfx/*.wav 16개를 만든다
(나머지 녹음 소리는 tools/import_sfx.py).

    .venv/Scripts/python.exe tools/make_sfx.py

포맷은 22050Hz · 16비트 · 모노. 소리마다 노이즈·사인파·필터를 섞어 합성하고,
마지막에 최대 진폭을 정규화(클리핑 방지)한 뒤 앞뒤 5ms 페이드를 넣는다(딸깍 소리 방지).
씨앗을 고정해 두어 몇 번을 돌려도 같은 파일이 나온다.
"""

import math
import os
import random
import struct
import wave

SAMPLE_RATE = 22050  # 효과음이라 고음역이 많이 필요 없다. 파일도 작다
PEAK = 0.89  # 정규화 목표 최대 진폭 (1.0 직전 여유 — 재생기 리샘플링에서 넘치지 않게)
FADE_SECONDS = 0.005  # 시작·끝 페이드 5ms: 첫·마지막 샘플이 0에서 출발·도착해 딸깍이 안 난다
SEED = 2024  # 노이즈 씨앗 고정 — 다시 만들어도 같은 소리

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sfx")  # tools/ → 프로젝트 폴더/assets/sfx

rng = random.Random(SEED)


# --- 기본 재료 ----------------------------------------------------------------
def sample_count(seconds):
    return int(SAMPLE_RATE * seconds)


def white_noise(n):
    return [rng.uniform(-1.0, 1.0) for _ in range(n)]


def lowpass(samples, cutoff_start, cutoff_end=None):
    """1차 저역 통과. 차단 주파수가 시작→끝으로 선형으로 바뀐다 (쓸림 표현)."""
    if cutoff_end is None:
        cutoff_end = cutoff_start
    out = []
    y = 0.0
    n = len(samples)
    for i, x in enumerate(samples):
        cutoff = cutoff_start + (cutoff_end - cutoff_start) * (i / max(n - 1, 1))
        alpha = 1.0 - math.exp(-2.0 * math.pi * cutoff / SAMPLE_RATE)
        y += alpha * (x - y)
        out.append(y)
    return out


def highpass(samples, cutoff_start, cutoff_end=None):
    """원신호 − 저역 = 고역. 높은 쪽만 남겨 '쉭' 같은 쓸림을 만든다."""
    low = lowpass(samples, cutoff_start, cutoff_end)
    return [x - l for x, l in zip(samples, low)]


def sweep(n, freq_start, freq_end, shape="sine"):
    """주파수가 시작→끝으로 지수 곡선을 따라 바뀌는 톤 (위상을 누적해 끊김 없이)."""
    out = []
    phase = 0.0
    for i in range(n):
        t = i / max(n - 1, 1)
        freq = freq_start * (freq_end / freq_start) ** t
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        if shape == "square":
            out.append(1.0 if math.sin(phase) >= 0 else -1.0)
        elif shape == "saw":
            out.append(((phase / math.pi) % 2.0) - 1.0)
        else:
            out.append(math.sin(phase))
    return out


def tone(n, freq, shape="sine"):
    return sweep(n, freq, freq, shape)


def envelope(n, attack, decay_power=1.0, hold=0.0):
    """attack 초 동안 0→1로 오르고, hold 초 유지한 뒤 (1−t)^decay_power로 줄어든다."""
    attack_n = max(1, sample_count(attack))
    hold_n = sample_count(hold)
    out = []
    for i in range(n):
        if i < attack_n:
            out.append(i / attack_n)
        elif i < attack_n + hold_n:
            out.append(1.0)
        else:
            t = (i - attack_n - hold_n) / max(n - attack_n - hold_n, 1)
            out.append((1.0 - t) ** decay_power)
    return out


def exp_decay(n, seconds_to_tenth):
    """seconds_to_tenth 초마다 1/10로 줄어드는 지수 감쇠 (타격음 꼬리)."""
    k = math.log(10.0) / (seconds_to_tenth * SAMPLE_RATE)
    return [math.exp(-k * i) for i in range(n)]


def mul(*tracks):
    n = min(len(t) for t in tracks)
    out = [1.0] * n
    for track in tracks:
        for i in range(n):
            out[i] *= track[i]
    return out


def mix(n, *layers):
    """(트랙, 크기, 시작 초) 묶음들을 길이 n 버퍼에 더한다."""
    out = [0.0] * n
    for track, gain, start in layers:
        offset = sample_count(start)
        for i, value in enumerate(track):
            j = offset + i
            if j >= n:
                break
            out[j] += value * gain
    return out


def soft_clip(samples, drive):
    """tanh 포화 — 노이즈 터짐을 두껍고 거칠게. 정규화 전에 쓴다 (출력은 정규화가 다시 맞춘다)."""
    return [math.tanh(x * drive) for x in samples]


def finish(samples):
    """정규화(최대 진폭 PEAK) + 앞뒤 5ms 선형 페이드."""
    peak = max(abs(x) for x in samples) or 1.0
    out = [x / peak * PEAK for x in samples]
    fade_n = sample_count(FADE_SECONDS)
    n = len(out)
    for i in range(min(fade_n, n)):
        gain = i / fade_n
        out[i] *= gain
        out[n - 1 - i] *= gain
    return out


def write_wav(name, samples):
    path = os.path.join(OUT_DIR, name)
    data = b"".join(
        struct.pack("<h", max(-32767, min(32767, int(round(x * 32767))))) for x in samples
    )
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)  # 16비트
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(data)
    return path


# --- 소리들 -------------------------------------------------------------------
def attack_swing():
    """80ms: 고주파 노이즈가 아래로 쓸린다 (칼이 공기를 가르는 쉭)."""
    n = sample_count(0.080)
    noise = highpass(white_noise(n), 5000, 1200)
    return mul(noise, envelope(n, 0.012, 1.6))


def attack_hit():
    """120ms: 짧은 노이즈 터짐 + 낮은 사인파 (퍽)."""
    n = sample_count(0.120)
    burst = mul(lowpass(white_noise(n), 3500), exp_decay(n, 0.030))
    body = mul(sweep(n, 180, 90), exp_decay(n, 0.090))
    return soft_clip(mix(n, (burst, 0.9, 0.0), (body, 1.0, 0.0)), 1.8)


def heavy_hit():
    """250ms: attack_hit보다 낮고 길게 (쿵 섞인 퍽)."""
    n = sample_count(0.250)
    burst = mul(lowpass(white_noise(n), 2200), exp_decay(n, 0.060))
    body = mul(sweep(n, 120, 50), exp_decay(n, 0.200))
    sub = mul(tone(n, 45), exp_decay(n, 0.220))
    return soft_clip(mix(n, (burst, 0.9, 0.0), (body, 1.0, 0.0), (sub, 0.6, 0.0)), 2.2)


def player_hurt():
    """200ms: 거친 노이즈가 아래로 떨어진다 (찢기는 듯한 피격)."""
    n = sample_count(0.200)
    # 사각파로 진폭을 거칠게 끊은 노이즈 + 아래로 떨어지는 톱니파
    crackle = mul(white_noise(n), [0.5 + 0.5 * v for v in sweep(n, 90, 30, "square")])
    falling_noise = lowpass(crackle, 4000, 600)
    growl = mul(sweep(n, 320, 90, "saw"), [0.5] * n)
    return soft_clip(mul(mix(n, (falling_noise, 1.0, 0.0), (growl, 0.5, 0.0)),
                         envelope(n, 0.006, 1.3)), 2.5)


def dodge():
    """150ms: 바람 빠지는 듯한 부드러운 노이즈 (휙 — 공격 스윙보다 낮고 둥글다)."""
    n = sample_count(0.150)
    breath = lowpass(highpass(white_noise(n), 400), 2500, 700)
    # 가운데가 부풀었다 빠지는 종 모양 — 날카로운 시작이 없다
    bell = [math.sin(math.pi * i / (n - 1)) ** 1.5 for i in range(n)]
    return mul(breath, bell)


def lane_switch():
    """100ms: 짧고 건조한 클릭 (발 디딤 — 꼬리를 거의 남기지 않는다)."""
    n = sample_count(0.100)
    tick = mul(highpass(white_noise(n), 2000), exp_decay(n, 0.008))
    knock = mul(tone(n, 900), exp_decay(n, 0.015))
    # 5ms 뒤에 친다 — 바로 시작하면 클릭의 머리가 시작 페이드에 묻혀 사라진다
    return mix(n, (tick, 1.0, FADE_SECONDS), (knock, 0.6, FADE_SECONDS))


def telegraph():
    """250ms: 음이 위로 올라간다 (경고 — 밝은 사각파 상승, 거칠지 않게 저역으로 다듬는다)."""
    n = sample_count(0.250)
    rise = lowpass(sweep(n, 330, 990, "square"), 3000)
    shimmer = sweep(n, 660, 1980)
    return mul(mix(n, (rise, 0.8, 0.0), (shimmer, 0.3, 0.0)), envelope(n, 0.020, 0.7, 0.150))


def impact():
    """300ms: 낮은 쿵 (보스 공격 착탄 — 땅이 울리는 저음 + 흙먼지 노이즈)."""
    n = sample_count(0.300)
    thump = mul(sweep(n, 90, 35), exp_decay(n, 0.260))
    dust = mul(lowpass(white_noise(n), 900, 200), exp_decay(n, 0.120))
    return soft_clip(mix(n, (thump, 1.0, 0.0), (dust, 0.8, 0.0)), 2.0)


def part_break():
    """500ms: 금속이 끊어지는 날카로운 소리 + 파편 노이즈 — 이 게임의 하이라이트.

    가장 두껍게: ① 끊기는 순간의 큰 노이즈 터짐 ② 낮은 몸통 쿵 ③ 서로 어긋난 고음 금속
    공명(비화성 배음이라 '쨍' 하고 금속처럼 들린다) ④ 그 뒤로 흩어지는 사슬 파편 짤랑임.
    """
    n = sample_count(0.500)
    snap = soft_clip(mul(highpass(white_noise(n), 1500), exp_decay(n, 0.080)), 3.0)
    body = mul(sweep(n, 150, 55), exp_decay(n, 0.220))
    ring = [0.0] * n
    for freq, gain, tail in ((1870, 1.0, 0.35), (2630, 0.7, 0.28), (3410, 0.55, 0.22), (4890, 0.35, 0.15)):
        partial = mul(sweep(n, freq * 1.04, freq), exp_decay(n, tail))
        ring = [a + b * gain for a, b in zip(ring, partial)]
    # 파편: 짧은 금속 똑똑이를 0.06~0.45초 사이에 흩뿌린다
    debris_layers = []
    for _ in range(14):
        m = sample_count(0.040)
        freq = rng.uniform(2500, 6000)
        chip = mul(tone(m, freq), exp_decay(m, 0.012))
        debris_layers.append((chip, rng.uniform(0.25, 0.55), rng.uniform(0.06, 0.45)))
    debris = mix(n, *debris_layers)
    return soft_clip(
        mix(n, (snap, 1.0, 0.0), (body, 0.9, 0.0), (ring, 0.45, 0.004), (debris, 0.6, 0.0)),
        2.4,  # 다른 소리보다 강하게 포화 — 꽉 찬 밀도로 가장 두껍게 들린다
    )


# 교회 종의 비화성 배음 (기본음 대비 비율, 크기, 1/10로 줄어드는 초). 낮은 쪽이 오래 운다 —
#   밝은 사인 화음 대신 이 배음을 낮은 음에 얹으면 무겁고 어두운 "봉인의 종"이 된다
BELL_PARTIALS = (
    (0.50, 0.55, 2.4),  # 허밍음 — 한 옥타브 아래, 가장 길게
    (1.00, 1.00, 1.6),
    (1.19, 0.55, 1.2),  # 단3도 — 종이 단조로 들리는 이유
    (1.50, 0.40, 0.9),
    (2.00, 0.35, 0.7),
    (2.51, 0.20, 0.45),
    (2.66, 0.18, 0.40),
    (3.01, 0.12, 0.30),
)


def bell(n, freq, length_scale=1.0, brightness=1.0):
    """낮은 종 한 번. brightness < 1이면 위 배음을 더 줄여 둔탁하게."""
    out = [0.0] * n
    for index, (ratio, gain, tail) in enumerate(BELL_PARTIALS):
        partial = mul(tone(n, freq * ratio), exp_decay(n, tail * length_scale))
        g = gain * (brightness ** index)
        for i in range(n):
            out[i] += partial[i] * g
    strike = mul(lowpass(tone(n, freq * 4.2), 1500), exp_decay(n, 0.02))  # 때리는 순간의 쇳소리
    return [a + 0.25 * b for a, b in zip(out, strike)]


def seal_complete():
    """1.2초: 낮은 종이 세 번 — 봉인이 닫힌다 (A단조로 내려앉는다: A3 → E3 → A2).

    예전의 밝은 장3화음 상승은 어두운 분위기와 맞지 않았다. 종소리는 무겁고 길게 남는다.
    """
    length = 1.20
    n = sample_count(length)
    layers = []
    # 노트북 스피커는 150Hz 아래가 거의 안 나온다 — 마지막 종도 A2(110Hz)까지만 내린다
    for start, freq, gain in ((0.00, 220.0, 0.8), (0.22, 164.81, 0.9), (0.44, 110.0, 1.0)):
        m = sample_count(length - start)
        layers.append((bell(m, freq, 0.55, 0.8), gain, start))
    return soft_clip(mix(n, *layers), 1.3)


def chain_wind():
    """1.35초: 사슬이 감기는 소리 — 최종 보스가 양옆의 둘을 끌어당겨 흡수하는 동안.

    점점 빨라지는 금속 짤랑임(간격 0.12초 → 0.025초) 위에 낮게 차오르는 울림과 쇳소리 노이즈가
    커진다. 끝(둘이 닿는 순간)에 가장 크다 — 거기서 부위 파괴음이 이어받는다.
    """
    length = 1.35
    n = sample_count(length)
    clinks = []
    t = 0.02
    while t < length - 0.03:
        progress = t / length
        m = sample_count(0.035)
        freq = rng.uniform(2200, 4200)
        # 비화성 두 배음 — 사슬 고리끼리 부딪는 쨍그랑
        ring = [a + 0.6 * b for a, b in zip(tone(m, freq), tone(m, freq * 1.47))]
        clink = mul(ring, exp_decay(m, 0.014))
        clinks.append((clink, 0.25 + 0.55 * progress, t))
        t += 0.12 - 0.095 * progress ** 0.8  # 끌려올수록 촘촘해진다
    metal = mix(n, *clinks)
    rumble = sweep(n, 38, 110)
    grind = lowpass(highpass(white_noise(n), 900), 2600)
    swell = [(i / n) ** 1.6 for i in range(n)]  # 끝으로 갈수록 커진다
    rattle = [0.5 + 0.5 * math.sin(2 * math.pi * (6 + 18 * i / n) * i / SAMPLE_RATE) for i in range(n)]
    body = mul(mix(n, (rumble, 0.8, 0.0), (grind, 0.35, 0.0)), swell, rattle)
    return soft_clip(mix(n, (metal, 1.0, 0.0), (body, 1.0, 0.0)), 1.6)


def chain_tighten():
    """220ms: 금속이 조여지는 짧은 소리 — 봉인 의식 성공. 톱니가 세 번 걸리며 올라가고 쨍 하고 멈춘다."""
    n = sample_count(0.220)
    layers = []
    for index, start in enumerate((0.0, 0.035, 0.070)):
        m = sample_count(0.030)
        click = mul(highpass(white_noise(m), 2500), exp_decay(m, 0.006))
        tick = mul(tone(m, 1400 + 500 * index), exp_decay(m, 0.010))  # 걸릴 때마다 음이 오른다
        layers.append((mix(m, (click, 0.8, 0.0), (tick, 0.6, 0.0)), 0.6 + 0.2 * index, start))
    m = sample_count(0.150)
    ring = [a + 0.5 * b for a, b in zip(tone(m, 2790), tone(m, 4130))]  # 조여 멈춘 쇠의 울림
    layers.append((mul(ring, exp_decay(m, 0.080)), 0.7, 0.070))
    cinch = mul(sweep(n, 220, 330), exp_decay(n, 0.060))  # 낮게 당겨지는 몸통
    layers.append((cinch, 0.6, 0.0))
    return soft_clip(mix(n, *layers), 1.4)


def chain_loosen():
    """450ms: 사슬이 풀리는 둔탁한 소리 — 봉인 의식 실패. 낮은 쿵 뒤로 고리가 느려지며 흘러내린다."""
    n = sample_count(0.450)
    thud = mul(sweep(n, 120, 48), exp_decay(n, 0.140))
    layers = [(thud, 1.0, 0.0)]
    t, gap = 0.03, 0.025
    while t < 0.42:
        m = sample_count(0.040)
        freq = max(500.0, 1500 - 2200 * t)  # 흘러내릴수록 낮게
        clink = lowpass(mul(tone(m, freq * rng.uniform(0.95, 1.05)), exp_decay(m, 0.018)), 1800)  # 둔하게
        layers.append((clink, 0.45 * (1.0 - t / 0.5), t))
        t += gap
        gap *= 1.22  # 점점 느려진다
    slack = mul(lowpass(white_noise(n), 700), exp_decay(n, 0.200))
    layers.append((slack, 0.5, 0.0))
    return soft_clip(mix(n, *layers), 1.8)


def awaken_roar():
    """1.4초: 거상의 각성 포효 — 보스 2 방패가 깨진 직후. 낮게 그르렁대며 차올랐다가 꺼진다.

    ① 아래로 처지는 톱니파 두 겹(조금 어긋난 음정이라 짐승 목소리처럼 탁하다)에 빠른 떨림
    ② 목을 긁는 거친 노이즈 ③ 처음의 쇳덩이 울림 — 방패가 깨진 금속 몸이 같이 운다.
    """
    length = 1.40
    n = sample_count(length)
    growl_a = lowpass(sweep(n, 92, 58, "saw"), 900, 500)
    growl_b = lowpass(sweep(n, 97, 61, "saw"), 900, 500)
    flutter = [0.65 + 0.35 * math.sin(2 * math.pi * (19 + 6 * i / n) * i / SAMPLE_RATE) for i in range(n)]
    swell = envelope(n, 0.25, 1.6, hold=0.35)  # 차오르고(0.25초) 버티다(0.35초) 꺼진다
    growl = mul(mix(n, (growl_a, 1.0, 0.0), (growl_b, 0.8, 0.0)), flutter, swell)
    rasp = mul(lowpass(highpass(white_noise(n), 400), 1800), swell)
    m = sample_count(0.6)
    clang = mul([a + 0.6 * b for a, b in zip(tone(m, 410), tone(m, 643))], exp_decay(m, 0.30))
    return soft_clip(mix(n, (growl, 1.0, 0.0), (rasp, 0.35, 0.0), (clang, 0.45, 0.0)), 2.0)


def echo(samples, taps=((0.043, 0.45), (0.089, 0.32), (0.151, 0.22), (0.233, 0.14)), tail=0.0):
    """여러 갈래 지연을 섞어 돌방 같은 잔향을 만든다. tail초만큼 길이를 늘려 꼬리를 남긴다."""
    n = len(samples) + sample_count(tail)
    out = samples + [0.0] * (n - len(samples))
    for delay, gain in taps:
        d = sample_count(delay)
        for i in range(len(samples)):
            j = i + d
            if j < n:
                out[j] += samples[i] * gain
    return lowpass(out, 2400)  # 잔향은 높은 소리를 먹는다 — 더 어둡게


def pad(n, freqs, attack, cutoff, detune=0.004):
    """톱니파 둘을 살짝 어긋나게 겹친 화음 (낮은 현·관악 같은 바탕). 천천히 차오른다."""
    out = [0.0] * n
    for freq in freqs:
        for d in (-detune, detune):
            voice = sweep(n, freq * (1 + d), freq * (1 + d), "saw")
            for i in range(n):
                out[i] += voice[i]
    swell = envelope(n, attack, 1.4, hold=attack * 0.5)
    return mul(lowpass(out, cutoff), swell)


def ui_move_dark():
    """60ms: 메뉴 이동 — 낮고 둔한 쇠붙이 똑 (밝은 딸깍 대신)."""
    n = sample_count(0.060)
    thump = mul(sweep(n, 220, 140), exp_decay(n, 0.025))
    tick = mul(lowpass(white_noise(n), 900), exp_decay(n, 0.008))
    return mix(n, (thump, 1.0, 0.0), (tick, 0.5, 0.0))


def ui_confirm_dark():
    """300ms: 메뉴 결정 — 무거운 쇠 걸쇠가 걸리는 텅 + 짧은 낮은 울림."""
    n = sample_count(0.300)
    clunk = mul(lowpass(white_noise(n), 1200), exp_decay(n, 0.03))
    body = mul(sweep(n, 160, 90), exp_decay(n, 0.10))
    ring = mul([a + 0.6 * b for a, b in zip(tone(n, 311), tone(n, 467))], exp_decay(n, 0.18))
    return soft_clip(mix(n, (clunk, 0.8, 0.0), (body, 1.0, 0.0), (ring, 0.25, 0.01)), 1.5)


def ui_pause_dark():
    """550ms: 일시정지 — 사슬이 한 번 출렁이며 내려앉는 소리 (낮은 쿵 + 둔한 고리 몇 개)."""
    n = sample_count(0.550)
    boom = mul(sweep(n, 90, 45), exp_decay(n, 0.22))
    layers = [(boom, 1.0, 0.0)]
    for k, start in enumerate((0.0, 0.05, 0.11, 0.19)):
        m = sample_count(0.05)
        clink = lowpass(mul(tone(m, 700 - 80 * k), exp_decay(m, 0.02)), 1100)
        layers.append((clink, 0.35, start))
    return echo(mix(n, *layers))


def game_start_dark():
    """2.2초: 게임 시작 — 아주 낮은 종 하나와 쇠를 긁는 소리 (봉인의 문이 열린다)."""
    length = 2.2
    n = sample_count(length)
    toll = bell(n, 98.0, 1.0, 0.75)  # G2 — 화면이 바뀐 뒤에도 길게 울린다 (G1은 작은 스피커에서 안 들린다)
    scrape = mul(lowpass(highpass(white_noise(n), 500, 300), 1600, 700), envelope(n, 0.08, 2.0))
    return soft_clip(mix(n, (toll, 1.0, 0.0), (scrape, 0.25, 0.0)), 1.2)


def jingle_seal_good():
    """2.4초: 봉인 의식을 잘 마쳤다 — 단조 화음이 차오르다 마지막에 열린 5도로 가라앉는다 (어둡지만 해결)."""
    length = 2.4
    n = sample_count(length)
    a_minor = pad(sample_count(1.3), (110.0, 130.81, 164.81), 0.25, 900)  # A2 C3 E3
    open_fifth = pad(sample_count(1.3), (110.0, 164.81, 220.0), 0.10, 1100)  # A2 E3 A3 — 3도가 빠져 엄숙하다
    toll = bell(sample_count(1.6), 110.0, 0.7, 0.7)
    body = mix(n, (a_minor, 0.5, 0.0), (open_fifth, 0.55, 1.0), (toll, 0.8, 1.0))
    return soft_clip(echo(body)[:n], 1.2)


def jingle_seal_weak():
    """2.4초: 봉인이 약했다 — 낮은 단조 화음이 반음씩 미끄러져 내려간다 (불안하게 남는다)."""
    length = 2.4
    n = sample_count(length)
    first = pad(sample_count(1.2), (110.0, 130.81, 164.81), 0.20, 800)  # A단조
    second = pad(sample_count(1.4), (103.83, 123.47, 155.56), 0.15, 700)  # G#단조 — 반음 아래로 처진다
    toll = bell(sample_count(1.4), 103.83, 0.6, 0.5)
    body = mix(n, (first, 0.55, 0.0), (second, 0.55, 1.0), (toll, 0.6, 1.0))
    return soft_clip(echo(body)[:n], 1.2)


def jingle_death():
    """2.8초: 쓰러짐 — 깊은 종이 증4도(악마의 음정)로 부딪히며 떨어지고 땅울림이 깔린다."""
    length = 2.8
    n = sample_count(length)
    toll_a = bell(n, 146.83, 0.9, 0.7)  # D3
    toll_b = bell(sample_count(length - 0.35), 103.83, 1.0, 0.6)  # G#2 — D와 증4도
    rumble = mul(lowpass(white_noise(n), 160), envelope(n, 0.3, 1.5))
    drop = mul(sweep(n, 70, 30), exp_decay(n, 0.9))
    return soft_clip(mix(n, (toll_a, 0.8, 0.0), (toll_b, 0.9, 0.35), (rumble, 0.6, 0.0), (drop, 0.5, 0.0)), 1.4)


def jingle_ending():
    """4.0초: 엔딩 — 느린 화음 진행 Am → F → E(으뜸으로 끝나지 않는다)와 멀리서 울리는 종. 쓸쓸한 마무리."""
    length = 4.0
    n = sample_count(length)
    chords = (
        (0.0, (110.0, 130.81, 164.81)),  # Am
        (1.3, (87.31, 110.0, 130.81)),  # F
        (2.6, (82.41, 103.83, 123.47)),  # E — 단조 곡의 딸림화음, 닫히지 않은 채 남는다
    )
    layers = []
    for start, freqs in chords:
        layers.append((pad(sample_count(1.7), freqs, 0.45, 700), 0.45, start))
    for start, freq in ((0.0, 110.0), (2.6, 82.41)):  # A2, E2
        layers.append((bell(sample_count(length - start), freq, 0.9, 0.6), 0.7, start))
    return soft_clip(echo(mix(n, *layers))[:n], 1.1)


SOUNDS = {
    "attack_swing.wav": attack_swing,
    "attack_hit.wav": attack_hit,
    "heavy_hit.wav": heavy_hit,
    "player_hurt.wav": player_hurt,
    "dodge.wav": dodge,
    "lane_switch.wav": lane_switch,
    "telegraph.wav": telegraph,
    "impact.wav": impact,
    "part_break.wav": part_break,
    "seal_complete.wav": seal_complete,
    # 새 소리는 맨 뒤에 둔다 — 노이즈 씨앗을 앞 소리부터 순서대로 쓰므로, 뒤에 붙이면 기존 파일이 그대로다
    "chain_wind.wav": chain_wind,
    "chain_tighten.wav": chain_tighten,
    "chain_loosen.wav": chain_loosen,
    "awaken_roar.wav": awaken_roar,
    # 어두운 분위기에 맞춘 메뉴 소리·징글 (예전 Kenney ogg 대신)
    "ui_move.wav": ui_move_dark,
    "ui_confirm.wav": ui_confirm_dark,
    "ui_pause.wav": ui_pause_dark,
    "game_start.wav": game_start_dark,
    "jingle_seal_good.wav": jingle_seal_good,
    "jingle_seal_weak.wav": jingle_seal_weak,
    "jingle_death.wav": jingle_death,
    "jingle_ending.wav": jingle_ending,
}


# 녹음 소리로 바꾼 것 — tools/import_sfx.py가 assets/sfx_src/의 mp3로 만든다.
#   합성은 그대로 돌린다(노이즈 씨앗을 같은 순서로 써야 뒤 소리들이 그대로다). 파일만 쓰지 않는다
IMPORTED = {"attack_swing.wav", "attack_hit.wav", "heavy_hit.wav", "dodge.wav", "impact.wav", "part_break.wav"}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    written = 0
    for name, build in SOUNDS.items():
        samples = finish(build())
        if name in IMPORTED:
            continue
        write_wav(name, samples)
        written += 1
        print(f"{name:20s} {len(samples) / SAMPLE_RATE * 1000:5.0f}ms")
    print(f"{written}개 → {OUT_DIR}  (녹음 소리 {len(IMPORTED)}개는 tools/import_sfx.py)")


if __name__ == "__main__":
    main()
