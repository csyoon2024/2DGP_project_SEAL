"""UI 테두리 — Kenney Fantasy UI Borders(CC0)의 흰 픽셀 테두리를 색을 입혀 9조각으로 늘려 그린다.

    draw_panel(left, bottom, right, top)          # 어두운 바탕 + 테두리 (메뉴·카드·안내 상자)
    draw_divider(center_x, y, half_width)         # 가운데로 모이는 장식 선 (제목 아래)

좌표는 pico2d 기준(아래가 0). 원본은 48px 픽셀 그림이라 PIXEL_SCALE배로 키우고 최근접 보간으로
그려 픽셀이 뭉개지지 않게 한다. 파일이 없으면 바탕과 단순 선으로 대신한다.
"""

import os

import sdl2
import sdl2.sdlimage as sdlimage

import arena_scene as arena
from arena_scene import HEIGHT

UI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "ui")  # src/ → 프로젝트 폴더/assets/ui
# 원본 픽셀 배율 — 48px 테두리의 모서리 장식(16px)이 화면에서 32px로 또렷하게 보인다
PIXEL_SCALE = 2
CORNER = 16  # 원본에서 늘리지 않는 모서리 조각 크기 (px)
# 바탕·테두리 색 — 전투 화면 팔레트(어두운 남색 바탕, 붉은 봉인색 강조)와 맞춘다
PANEL_FILL = (14, 16, 24, 236)
BORDER_RGB = (150, 136, 120)  # 평소 — 바랜 놋쇠
BORDER_SELECTED_RGB = (255, 107, 53)  # 고른 항목 — 전투 화면 앞줄 강조색
DIVIDER_RGB = (224, 28, 44)  # 봉인 붉은색

_textures = {}


def _renderer():
    import pico2d

    return pico2d.open_canvas.__globals__.get("renderer")


def _texture(name):
    if name not in _textures:
        _textures[name] = None
        renderer = _renderer()
        path = os.path.join(UI_DIR, name)
        if renderer is not None and os.path.exists(path):
            previous = sdl2.SDL_GetHint(sdl2.SDL_HINT_RENDER_SCALE_QUALITY)
            sdl2.SDL_SetHint(sdl2.SDL_HINT_RENDER_SCALE_QUALITY, b"0")  # 픽셀 그림 — 최근접
            texture = sdlimage.IMG_LoadTexture(renderer, path.encode("utf-8"))
            sdl2.SDL_SetHint(sdl2.SDL_HINT_RENDER_SCALE_QUALITY, previous or b"1")
            if texture:
                w, h = sdl2.c_int(), sdl2.c_int()
                sdl2.SDL_QueryTexture(texture, None, None, w, h)
                _textures[name] = (texture, w.value, h.value)
    return _textures[name]


def _blit(texture, src, dst, flip=sdl2.SDL_FLIP_NONE):
    sx, sy, sw, sh = src
    dx, dy, dw, dh = dst
    if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return
    sdl2.SDL_RenderCopyExF(
        _renderer(), texture, sdl2.SDL_Rect(int(sx), int(sy), int(sw), int(sh)),
        sdl2.SDL_FRect(dx, dy, dw, dh), 0.0, None, flip,
    )


def _tinted(texture, rgb, alpha):
    sdl2.SDL_SetTextureColorMod(texture, *rgb)
    sdl2.SDL_SetTextureAlphaMod(texture, alpha)


def draw_panel(left, bottom, right, top, selected=False, fill=PANEL_FILL, alpha=255, border="panel_border.png"):
    """어두운 바탕 위에 9조각 테두리. selected면 강조색 테두리."""
    inset = 4 * PIXEL_SCALE  # 테두리 바깥 장식 안쪽까지만 칠한다 (모서리 밖으로 바탕이 삐져나오지 않게)
    r, g, b, a = fill
    arena.set_draw_rgb(r, g, b, round(a * alpha / 255))
    arena.draw_filled_rectangle(left + inset, bottom + inset, right - inset, top - inset)
    loaded = _texture("panel_border_select.png" if selected else border)
    rgb = BORDER_SELECTED_RGB if selected else BORDER_RGB
    if loaded is None:
        arena.set_draw_rgb(*rgb, alpha)
        arena.draw_rectangle(left + inset, bottom + inset, right - inset, top - inset)
        return
    texture, tw, th = loaded
    _tinted(texture, rgb, alpha)
    c = CORNER
    d = CORNER * PIXEL_SCALE
    width, height = right - left, top - bottom
    x0, y0 = left, HEIGHT - top  # SDL 좌표(위가 0)
    columns = ((0, c, x0, d), (c, tw - 2 * c, x0 + d, width - 2 * d), (tw - c, c, x0 + width - d, d))
    rows = ((0, c, y0, d), (c, th - 2 * c, y0 + d, height - 2 * d), (th - c, c, y0 + height - d, d))
    for row_index, (sy, sh, dy, dh) in enumerate(rows):
        for col_index, (sx, sw, dx, dw) in enumerate(columns):
            if row_index == 1 and col_index == 1:
                continue  # 가운데는 원본이 흰 바탕이 아니라도 비워 둔다 (바탕은 위에서 칠했다)
            _blit(texture, (sx, sy, sw, sh), (dx, dy, dw, dh))
    _tinted(texture, (255, 255, 255), 255)


def draw_divider(center_x, y, half_width, rgb=DIVIDER_RGB, alpha=255):
    """가운데에서 만나는 장식 선 둘 (왼쪽은 원본, 오른쪽은 좌우 반전). y는 선의 세로 중심."""
    loaded = _texture("divider_fade.png")
    if loaded is None:
        arena.set_draw_rgb(*rgb, alpha)
        arena.draw_line(center_x - half_width, y, center_x + half_width, y)
        return
    texture, tw, th = loaded
    _tinted(texture, rgb, alpha)
    h = th * PIXEL_SCALE
    top = HEIGHT - y - h / 2
    _blit(texture, (0, 0, tw, th), (center_x - half_width, top, half_width, h))
    _blit(texture, (0, 0, tw, th), (center_x, top, half_width, h), sdl2.SDL_FLIP_HORIZONTAL)
    _tinted(texture, (255, 255, 255), 255)
