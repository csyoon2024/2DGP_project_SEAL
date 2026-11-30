"""녹음 효과음(assets/sfx_src/*.mp3)을 게임용 wav로 바꾼다 (한 번 돌리는 도구).

    .venv/Scripts/python.exe tools/make_sfx.py     # 합성음 먼저 (아래 이름들은 make_sfx가 건너뛴다)
    .venv/Scripts/python.exe tools/import_sfx.py   # 그다음 녹음 소리

소리마다:
  1. SDL_mixer로 mp3를 읽어 22050Hz 모노로 섞는다
  2. 앞쪽 무음을 자른다 — 칼 소리는 원본이 0.1초 늦게 시작해 휘두르는 순간보다 늦게 들렸다
  3. MAX_SECONDS 길이에서 끊고 끝을 페이드 아웃 (긴 꼬리가 다음 타격과 겹치지 않게)
  4. 여러 재료를 겹칠 수 있다 — 부위 파괴는 합성 사슬 끊김(make_sfx) 위에 돌 무너지는 소리를 얹는다
  5. make_sfx와 같은 최대 진폭(PEAK)으로 정규화해 sfx.py의 볼륨·겹침 규칙을 그대로 쓴다
"""

import array
import ctypes
import os
import sys

import sdl2
from sdl2 import sdlmixer as mx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 같은 tools/의 make_sfx
import make_sfx  # noqa: E402  (합성 재료·wav 쓰기·정규화를 같이 쓴다)

SRC_DIR = os.path.join(ROOT, "assets", "sfx_src")
SR = make_sfx.SAMPLE_RATE
LEAD_THRESHOLD = 0.03  # 최대 진폭의 3%를 넘는 첫 지점을 소리의 시작으로 본다
LEAD_KEEP = 0.004  # 시작점 앞으로 남기는 여유 (초) — 어택이 잘려 딸깍거리지 않게
FADE_OUT = 0.06  # 끊는 자리의 페이드 아웃 (초)

# 게임 소리 이름 → (재료 목록, 최대 길이 초[, 포화]). 재료 = (파일 또는 "synth:함수", 크기, 시작 초)
#   포화(tanh drive): 순간 최대값만 크고 몸통이 작은 녹음을 눌러 평균 음량을 올린다
TARGETS = {
    "attack_swing": ((("sword_cut_2.mp3", 1.0, 0.0),), 0.45),  # 기본 공격 — 짧은 칼바람
    "attack_swing_b": ((("sword_cut_1.mp3", 1.0, 0.0),), 0.45),  # 기본 공격 번갈아 — 같은 소리 반복을 피한다
    "heavy_swing": ((("sword_combo_22.mp3", 1.0, 0.0),), 0.60),  # 강공격 — 더 길고 무거운 휘두름
    "attack_hit": ((("attack_match.mp3", 1.0, 0.0),), 0.45),  # 기본 적중
    # 강공격 적중 — 쇠망치가 박히는 소리. 원본은 첫 타격만 뾰족해 볼륨 최대로도 작다 → 포화 4
    "heavy_hit": ((("hammer.mp3", 1.0, 0.0),), 0.60, 4.0),
    # 보스 공격 착탄 — 폭발 같은 쿵. 포화 2로 몸통을 조금 키운다
    "impact": ((("big_bomb.mp3", 1.0, 0.0),), 0.80, 2.0),
    "dodge": ((("cloud_spread.mp3", 1.0, 0.0),), 0.50),  # 회피 — 먼지가 퍼지는 휙
    # 부위 파괴: 사슬 끊김(합성) + 돌덩이가 무너지는 소리 — 거상의 팔이 부서진다
    "part_break": ((("synth:part_break", 1.0, 0.0), ("stone.mp3", 0.8, 0.02)), 0.70),
}


def decode(path):
    chunk = mx.Mix_LoadWAV(path.encode("utf-8"))
    if not chunk:
        raise OSError(f"{path}: {mx.Mix_GetError()}")
    freq, fmt, channels = ctypes.c_int(), ctypes.c_uint16(), ctypes.c_int()
    mx.Mix_QuerySpec(ctypes.byref(freq), ctypes.byref(fmt), ctypes.byref(channels))
    raw = array.array("h", ctypes.string_at(chunk.contents.abuf, chunk.contents.alen))
    ch = channels.value
    mono = [sum(raw[i:i + ch]) / (ch * 32768.0) for i in range(0, len(raw), ch)]
    mx.Mix_FreeChunk(chunk)
    return mono


def trim_lead(samples):
    peak = max(abs(x) for x in samples) or 1.0
    for i, x in enumerate(samples):
        if abs(x) > peak * LEAD_THRESHOLD:
            return samples[max(0, i - make_sfx.sample_count(LEAD_KEEP)):]
    return samples


def synth(name):
    """make_sfx의 합성음을 make_sfx가 만드는 것과 똑같이 (앞 소리부터 같은 순서로 노이즈를 쓴다)."""
    make_sfx.rng.seed(make_sfx.SEED)
    for file_name, build in make_sfx.SOUNDS.items():
        samples = build()
        if file_name == name + ".wav":
            return samples
    raise KeyError(name)


def build(layers, max_seconds, drive=None):
    n = make_sfx.sample_count(max_seconds)
    out = [0.0] * n
    for source, gain, start in layers:
        if source.startswith("synth:"):
            samples = synth(source[len("synth:"):])
        else:
            samples = trim_lead(decode(os.path.join(SRC_DIR, source)))
        peak = max(abs(x) for x in samples) or 1.0
        offset = make_sfx.sample_count(start)
        for i, x in enumerate(samples):
            j = offset + i
            if j >= n:
                break
            out[j] += x / peak * gain
    fade = make_sfx.sample_count(FADE_OUT)
    for i in range(fade):
        out[n - 1 - i] *= i / fade
    while len(out) > 1 and abs(out[-1]) < 1e-4:  # 끝의 무음은 버린다
        out.pop()
    if drive:
        out = make_sfx.soft_clip(out, drive)
    return make_sfx.finish(out)


def main():
    sdl2.SDL_Init(sdl2.SDL_INIT_AUDIO)
    if mx.Mix_OpenAudio(SR, sdl2.AUDIO_S16SYS, 2, 1024) != 0:
        raise SystemExit("오디오 장치를 열 수 없다")
    os.makedirs(make_sfx.OUT_DIR, exist_ok=True)
    for name, (layers, max_seconds, *drive) in TARGETS.items():
        samples = build(layers, max_seconds, *drive)
        make_sfx.write_wav(name + ".wav", samples)
        rms = (sum(x * x for x in samples) / len(samples)) ** 0.5
        print(f"{name:16s} {len(samples) / SR * 1000:5.0f}ms  rms {rms:.3f}")
    mx.Mix_CloseAudio()


if __name__ == "__main__":
    main()
