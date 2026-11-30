"""배경음 — 어두운 앰비언스(assets/music/ambience.mp3)를 게임 내내 반복해서 깐다.

    music.start()          # open_canvas() 뒤에 한 번 (GameFramework.open이 부른다)
    music.set_muted(True)  # 일시정지 메뉴의 "배경음 끄기"

효과음(sfx.py)과는 따로 SDL_mixer의 음악 채널 하나로 돈다. 파일이 없거나 오디오 장치가 없으면
조용히 빠지고 게임은 그대로 돈다.
"""

import os

# src/ → 프로젝트 폴더/assets/music/ambience.mp3
MUSIC_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "music", "ambience.mp3")
# 음악 볼륨 (SDL_mixer 0~128). 원본이 최대 진폭 1.0까지 가는 앰비언스라 효과음(타격 64~128) 아래에
#   깔리도록 낮게 — 귀 기울이면 들리고, 타격·예고 소리는 가리지 않는다
VOLUME = 44
FADE_IN_MS = 2500  # 처음 켤 때 서서히 — 타이틀이 뜨자마자 확 들어오지 않게

_music = None
_muted = False


def start():
    global _music
    if _music is not None or not os.path.exists(MUSIC_PATH):
        return
    try:
        import pico2d
        from sdl2.sdlmixer import Mix_FadeInMusic

        _music = pico2d.load_music(MUSIC_PATH)
        _music.set_volume(VOLUME)
        Mix_FadeInMusic(_music.music, -1, FADE_IN_MS)  # -1 = 끝없이 반복
    except Exception:
        _music = None  # 오디오 꺼짐·mp3 미지원 — 배경음 없이 진행


def set_muted(muted):
    global _muted
    _muted = muted
    if _music is not None:
        _music.set_volume(0 if muted else VOLUME)


def is_muted():
    return _muted
