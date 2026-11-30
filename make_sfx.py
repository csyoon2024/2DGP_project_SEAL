"""효과음 생성기 — 표준 라이브러리(wave, struct, math, random)만으로 assets/sfx/*.wav 14개를 만든다.

    .venv/Scripts/python.exe make_sfx.py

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

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "sfx")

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


def seal_complete():
    """800ms: 음이 위로 세 번 올라가는 화음 (봉인 완료 — 장3화음이 단계마다 한 칸씩 오른다)."""
    n = sample_count(0.800)
    root = 261.63  # C4
    steps = (
        (0.00, (1.0, 1.25, 1.5)),        # C 장3화음
        (0.18, (1.5, 1.875, 2.25)),      # G (한 단계 위)
        (0.36, (2.0, 2.5, 3.0)),         # C 한 옥타브 위 — 마지막 음은 길게 울린다
    )
    layers = []
    for index, (start, ratios) in enumerate(steps):
        length = 0.800 - start
        m = sample_count(length)
        tail = 0.18 if index < 2 else 0.40
        env = mul(envelope(m, 0.010, 1.0), exp_decay(m, tail))
        for ratio in ratios:
            # 사인 + 약한 2배음: 종소리처럼 맑게
            voice = [a + 0.25 * b for a, b in zip(tone(m, root * ratio), tone(m, root * ratio * 2))]
            layers.append((mul(voice, env), 0.35, start))
    return mix(n, *layers)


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
}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, build in SOUNDS.items():
        samples = finish(build())
        write_wav(name, samples)
        print(f"{name:20s} {len(samples) / SAMPLE_RATE * 1000:5.0f}ms")
    print(f"{len(SOUNDS)}개 → {OUT_DIR}")


if __name__ == "__main__":
    main()
