"""효과음을 한곳에서 관리한다 — 로드·볼륨·겹침 방지.

    sfx.load_all()        # open_canvas() 뒤에 한 번 (GameFramework.open이 부른다)
    sfx.play("part_break")

wav는 make_sfx.py가 assets/sfx/에 만든다. 오디오 장치가 없거나 파일이 없으면 그 소리만
조용히 빠지고 게임은 그대로 돈다. load_all을 부르지 않은 상태(시뮬레이션·테스트)에서는
play가 아무것도 하지 않으므로 게임 로직에는 영향이 없다.
"""

import os
import time

SFX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "sfx")

# 소리별 볼륨 (SDL_mixer 0~128). 모든 wav는 같은 최대 진폭으로 정규화돼 있어 균형은 여기서만 잡는다.
#   여러 소리가 동시에 섞이면 합이 넘쳐 찢어지므로, 자주 나는 소리일수록 낮게 둔다.
VOLUMES = {
    "part_break": 128,     # 하이라이트 — 가장 크게
    "seal_complete": 128,  # 페이즈 클리어·봉인 — 가장 크게 (가끔만 난다)
    "heavy_hit": 100,      # 강공격 손맛: 기본 적중보다 한 단계 위
    "player_hurt": 96,     # 맞았다는 걸 놓치면 안 된다
    "impact": 88,          # 보스 착탄: 화면 흔들림과 같이 오므로 너무 크지 않게
    "attack_hit": 76,      # 가장 자주 나는 적중음 — 귀가 피곤하지 않게
    "telegraph": 64,       # 경고: 들리되 착탄보다 작게 (예고는 눈으로도 보인다)
    "attack_swing": 52,    # 휘두를 때마다 — 적중음에 묻히는 정도로
    "dodge": 52,           # 회피도 자주 쓴다
    "lane_switch": 32,     # 가장 작게 — 발 디딤 정도의 존재감
}

# 같은 소리를 다시 낼 수 있는 최소 간격(초). 고정 타임스텝은 한 렌더 프레임에 update를 여러 번
#   돌 수 있어(60Hz 기준 프레임이 늦으면 최대 15번), 한 프레임 안의 중복 재생을 이 간격으로 막는다.
#   40ms ≈ 60fps 두 프레임 반 — 겹쳐 두 배로 커지는 건 막고, 연타(기본 공격 0.3초 남짓)는 다 들린다.
MIN_REPLAY_GAP = 0.040

_sounds = {}
_last_played = {}


def load_all():
    """assets/sfx/의 wav를 모두 읽는다. 실패한 파일은 건너뛴다 (오디오 장치가 없어도 죽지 않는다)."""
    try:
        import pico2d
    except Exception:
        return
    for name, volume in VOLUMES.items():
        path = os.path.join(SFX_DIR, name + ".wav")
        if not os.path.exists(path):
            continue
        try:
            sound = pico2d.load_wav(path)
            sound.set_volume(volume)
        except Exception:
            continue  # 오디오 꺼짐(IOError)·깨진 파일 — 그 소리만 없이 진행
        _sounds[name] = sound


def play(name):
    sound = _sounds.get(name)
    if sound is None:
        return
    now = time.perf_counter()
    if now - _last_played.get(name, -1.0) < MIN_REPLAY_GAP:
        return
    _last_played[name] = now
    try:
        sound.play()  # 빈 채널이 없으면 SDL_mixer가 그냥 재생을 건너뛴다
    except Exception:
        pass
