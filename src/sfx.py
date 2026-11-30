"""효과음을 한곳에서 관리한다 — 로드·볼륨·겹침 방지.

    sfx.load_all()          # open_canvas() 뒤에 한 번 (GameFramework.open이 부른다)
    sfx.play("part_break")  # 이번 프레임에 낼 소리로 예약만 한다
    sfx.flush()             # 프레임마다 한 번 (GameFramework가 update 뒤에 부른다) — 실제 재생

wav는 make_sfx.py(합성)와 tools/import_sfx.py(녹음 mp3 → wav)가 assets/sfx/에 만든다.
녹음 소리(칼바람·적중·망치·폭발·회피·돌 무너짐)는 순간 최대값만 크고 평균 음량이 낮아서,
예전 합성음과 같은 크기로 들리게 "볼륨 × 평균 음량(rms)"을 예전 값에 맞춰 볼륨을 다시 정했다. 오디오 장치가 없거나 파일이 없으면 그 소리만
조용히 빠지고 게임은 그대로 돈다. load_all을 부르지 않은 상태(시뮬레이션·테스트)에서는
play가 아무것도 하지 않으므로 게임 로직에는 영향이 없다.

겹침 처리 (모든 wav는 최대 진폭 0.89로 정규화돼 있어, 둘만 겹쳐도 합이 1을 넘어 찢어진다):
  1. 한 프레임에 같은 소리는 한 번만 — 예약을 집합으로 모았다가 flush에서 한 번씩 낸다
  2. 덮기 — 부위 파괴·봉인 소리는 타격음을 이미 품고 있어, 같은 프레임의 적중·착탄음을 뺀다
  3. 한 프레임에 여러 소리가 나면 가장 큰 것만 제 볼륨, 나머지는 STACK_GAIN만큼 줄인다
  4. 하이라이트(부위 파괴·봉인)가 시작되면 울리던 소리를 모두 끊고 혼자 선다
     (머리가 가장 큰 소리라 앞 소리의 꼬리와 겹치면 넘친다. 끊는 딸깍은 파괴음 머리에 묻힌다)
  5. 덕킹 — 하이라이트가 울리는 동안 새로 나는 다른 소리는 DUCK_GAIN만큼 줄인다
  6. 전체 여유 — 모든 재생에 MASTER_GAIN을 곱한다
"""

import os
import time

SFX_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sfx")  # src/ → 프로젝트 폴더/assets/sfx

# 소리별 볼륨 (SDL_mixer 0~128). 모든 wav는 같은 최대 진폭으로 정규화돼 있어 균형은 여기서만 잡는다.
#   하이라이트 둘만 128이고 나머지는 서로 겹쳐도 넘치지 않을 만큼 낮춰 둔다.
VOLUMES = {
    "part_break": 128,     # 하이라이트 — 가장 크게 (사슬 끊김 + 돌 무너짐 녹음)
    "seal_complete": 128,  # 페이즈 클리어·봉인 — 낮은 종 세 번, 가장 크게 (가끔만 난다)
    "chain_wind": 116,     # 최종 보스 흡수 — 사슬이 감긴다. 전투에서 한 번뿐인 큰 연출
    "chain_tighten": 96,   # 봉인 의식 성공 — 조여지는 손맛 (다른 소리가 거의 없는 구간)
    "chain_loosen": 100,   # 봉인 의식 실패 — 성공보다 둔하고 조금 크게, 놓친 게 분명하게
    "awaken_roar": 120,    # 보스 2 각성 포효 — 부위 파괴음 바로 뒤에 혼자 선다 (전투에서 한 번뿐)
    "heavy_hit": 128,      # 강공격 손맛: 기본 적중보다 한 단계 위 (망치 녹음 — 예전 84 × rms 0.413/0.241, 상한 128)
    "player_hurt": 76,     # 맞았다는 걸 놓치면 안 된다
    "impact": 82,          # 보스 착탄: 화면 흔들림이 같이 오므로 받쳐 주는 정도 (폭발 녹음 — 64 × 0.395/0.307)
    "attack_hit": 82,      # 가장 자주 나는 적중음 — 귀가 피곤하지 않게 (녹음 — 64 × 0.341/0.267)
    "telegraph": 44,       # 경고: 들리되 착탄보다 작게 (예고는 눈으로도 보인다)
    "attack_swing": 92,    # 기본 공격 칼바람 — 적중음에 묻히는 정도로 (녹음 — 40 × 0.23/0.100)
    "attack_swing_b": 98,  # 기본 공격 번갈아 쓰는 칼바람 (같은 소리 반복을 피한다 — 40 × 0.23/0.094)
    "heavy_swing": 52,     # 강공격 휘두름 — 기본보다 한 단계 크게 (48 × 0.23/0.212)
    "dodge": 38,           # 회피도 자주 쓴다 (먼지 퍼지는 녹음 — 40 × 0.205/0.213)
    "lane_switch": 24,     # 가장 작게 — 발 디딤 정도의 존재감
    # --- 메뉴 소리·징글 ----------------------------------------------------------
    "ui_move": 44,          # 메뉴 항목 이동 — 낮은 똑. 자주 나니 작게
    "ui_confirm": 70,       # 메뉴 결정 — 쇠 걸쇠 텅
    "ui_pause": 76,         # 일시정지 열기·닫기 — 사슬이 출렁이는 쿵
    "game_start": 104,      # 타이틀에서 시작 — 아주 낮은 종 (낮은 소리는 같은 진폭이면 작게 들려 크게)
    "jingle_seal_good": 96,  # 봉인 의식 2겹 이상 — 단조 화음이 열린 5도로 가라앉는다
    "jingle_seal_weak": 96,  # 봉인 의식 0~1겹 — 반음 아래로 처진다
    "jingle_death": 104,    # 쓰러짐 — 증4도로 부딪히는 깊은 종
    "jingle_ending": 100,   # 엔딩 — 느린 Am → F → E와 먼 종
}
# 파일 확장자: 기본은 .wav, 여기 있는 것만 .ogg (지금은 없다)
OGG = set()

# 같은 프레임에 이 소리가 나면 함께 예약된 소리 중 이것들은 뺀다 (이미 그 타격감을 품고 있다)
COVERS = {
    "part_break": {"attack_hit", "heavy_hit", "impact"},
    "seal_complete": {"attack_hit", "heavy_hit", "impact", "telegraph", "part_break"},
}
# 하이라이트 소리가 울리는 시간(초, wav 길이) — 이 동안 새로 나는 다른 소리를 덕킹한다
HIGHLIGHT_SECONDS = {"part_break": 0.70, "seal_complete": 1.20, "chain_wind": 1.35, "awaken_roar": 1.40}
# 하이라이트가 울리는 동안 다른 소리의 배율 — 파괴음 꼬리 위에 피격·착탄이 얹혀도 파괴음이 앞에 선다
DUCK_GAIN = 0.45
# 한 프레임 두 번째 이후 소리의 배율 — 가장 큰 소리 하나가 앞에 서고 나머지는 받쳐 준다
STACK_GAIN = 0.6
# 전체 여유 배율 (모든 재생에 곱한다). 프레임이 다른 두 소리의 꼭짓점이 정확히 겹치는 최악의 경우
#   (강공격 연타 1.17, 파괴음 꼬리 위의 피격 1.13 등)를 0.94 이하로 내린다
MASTER_GAIN = 0.8

_sounds = {}
_pending = set()
_channels = []  # 지금까지 재생에 쓴 채널 번호 — 하이라이트가 시작될 때 끊을 대상
_highlight_until = 0.0
_muted = False  # 일시정지 메뉴의 "효과음 끄기"


def load_all():
    """assets/sfx/의 소리를 모두 읽는다. 실패한 파일은 건너뛴다 (오디오 장치가 없어도 죽지 않는다)."""
    try:
        import pico2d
    except Exception:
        return
    for name, volume in VOLUMES.items():
        path = os.path.join(SFX_DIR, name + (".ogg" if name in OGG else ".wav"))
        if not os.path.exists(path):
            continue
        try:
            sound = pico2d.load_wav(path)
            sound.set_volume(volume)
        except Exception:
            continue  # 오디오 꺼짐(IOError)·깨진 파일 — 그 소리만 없이 진행
        _sounds[name] = sound


def play(name):
    """이번 프레임에 낼 소리로 예약한다. 같은 프레임에 여러 번 불러도 한 번만 난다."""
    if name in _sounds and not _muted:
        _pending.add(name)


def set_muted(muted):
    """효과음을 끄거나 켠다. 끌 때는 울리던 소리도 멈춘다."""
    global _muted
    _muted = muted
    if muted:
        _pending.clear()
        _halt_all()


def is_muted():
    return _muted


def flush():
    """이번 프레임에 예약된 소리를 낸다 (덮기·쌓임 감쇠·하이라이트·덕킹을 적용해서)."""
    global _highlight_until
    if not _pending:
        return
    names = set(_pending)
    _pending.clear()
    for name in list(names):
        names -= COVERS.get(name, set())
    now = time.perf_counter()
    ducking = now < _highlight_until
    if any(name in HIGHLIGHT_SECONDS for name in names):
        _halt_all()
        ducking = False
    # 큰 소리부터 — 첫 소리만 제 볼륨, 뒤는 STACK_GAIN
    for index, name in enumerate(sorted(names, key=lambda n: -VOLUMES[n])):
        gain = 1.0 if index == 0 else STACK_GAIN
        if name in HIGHLIGHT_SECONDS:
            _highlight_until = now + HIGHLIGHT_SECONDS[name]
        elif ducking:
            gain *= DUCK_GAIN
        _play_now(_sounds[name], gain)


def _halt_all():
    try:
        from sdl2.sdlmixer import Mix_HaltChannel

        for channel in _channels:
            Mix_HaltChannel(channel)
    except Exception:
        pass
    _channels.clear()


def _play_now(sound, gain):
    """채널 볼륨으로 이번 재생만 줄인다. (청크 볼륨을 바꾸면 이미 울리는 같은 소리도 같이 바뀐다)"""
    try:
        from sdl2.sdlmixer import Mix_PlayChannel, Mix_Volume

        channel = Mix_PlayChannel(-1, sound.wav, 0)
        if channel >= 0:  # 빈 채널이 없으면 -1 — 그 소리는 건너뛴다
            Mix_Volume(channel, round(128 * gain * MASTER_GAIN))
            if channel not in _channels:
                _channels.append(channel)
    except Exception:
        try:
            sound.play()
        except Exception:
            pass
