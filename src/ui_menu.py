"""세로 메뉴 · 조작법 상자 · 일시정지 화면.

Menu: 위아래(↑↓ / W S)로 고르고 Enter·Space로 결정, 마우스로 가리키고 클릭해도 된다.
PauseMenu: 전투·봉인 의식·보스 사이 화면에서 Esc로 연다 (SceneManager가 씬 위에 띄운다).
"""

import pico2d

import arena_scene as arena
import music
import sfx
import ui_frame
from arena_scene import HEIGHT, WIDTH
from ui_text import draw_text

TEXT = (240, 230, 215)
TEXT_DIM = (150, 156, 170)
TEXT_SELECTED = (255, 196, 160)  # 고른 항목 글자 — 강조 테두리(주황)보다 밝게
TITLE_RGB = (240, 230, 215)

# 메뉴 항목 상자 크기와 간격 (px)
ITEM_WIDTH = 300
ITEM_HEIGHT = 54
ITEM_GAP = 12
ITEM_TEXT_SIZE = 22

UP_KEYS = (pico2d.SDLK_UP, pico2d.SDLK_w)
DOWN_KEYS = (pico2d.SDLK_DOWN, pico2d.SDLK_s)
CONFIRM_KEYS = (pico2d.SDLK_RETURN, pico2d.SDLK_KP_ENTER, pico2d.SDLK_SPACE)

# 조작법 (조작법 상자에 그대로 쓴다)
CONTROLS = (
    ("이동", "← →  /  A D"),
    ("기본 공격", "마우스 왼쪽"),
    ("강공격", "마우스 오른쪽"),
    ("회피", "Shift"),
    ("발판 전환", "Space"),
    ("봉인 의식", "Space 또는 공격 버튼"),
    ("일시정지", "Esc"),
)


def mouse_point(event):
    """SDL 마우스 좌표(위가 0) → pico2d 좌표."""
    return event.x, HEIGHT - 1 - event.y


class Menu:
    def __init__(self, items, center_x, top, selected=0):
        """items: (글자, 결과) 목록. 글자는 함수여도 된다 (효과음 켜짐/꺼짐처럼 바뀌는 글자)."""
        self.items = items
        self.center_x = center_x
        self.top = top
        self.selected = selected

    def item_rect(self, index):
        top = self.top - index * (ITEM_HEIGHT + ITEM_GAP)
        return (self.center_x - ITEM_WIDTH / 2, top - ITEM_HEIGHT, self.center_x + ITEM_WIDTH / 2, top)

    def item_at(self, x, y):
        for index in range(len(self.items)):
            left, bottom, right, top = self.item_rect(index)
            if left <= x <= right and bottom <= y <= top:
                return index
        return None

    def move(self, step):
        self.selected = (self.selected + step) % len(self.items)
        sfx.play("ui_move")

    def handle_event(self, event):
        """결정한 항목의 결과를 돌려준다. 아니면 None."""
        if event.type == pico2d.SDL_KEYDOWN:
            if event.key in UP_KEYS:
                self.move(-1)
            elif event.key in DOWN_KEYS:
                self.move(1)
            elif event.key in CONFIRM_KEYS:
                sfx.play("ui_confirm")
                return self.items[self.selected][1]
        elif event.type == pico2d.SDL_MOUSEMOTION:
            index = self.item_at(*mouse_point(event))
            if index is not None and index != self.selected:
                self.selected = index
                sfx.play("ui_move")
        elif event.type == pico2d.SDL_MOUSEBUTTONDOWN and event.button == pico2d.SDL_BUTTON_LEFT:
            index = self.item_at(*mouse_point(event))
            if index is not None:
                self.selected = index
                sfx.play("ui_confirm")
                return self.items[index][1]
        return None

    def draw(self):
        for index, (label, _) in enumerate(self.items):
            text = label() if callable(label) else label
            left, bottom, right, top = self.item_rect(index)
            chosen = index == self.selected
            ui_frame.draw_panel(left, bottom, right, top, selected=chosen)
            draw_text(self.center_x, (bottom + top) / 2, text, ITEM_TEXT_SIZE,
                      TEXT_SELECTED if chosen else TEXT, bold=chosen, align="center")


def draw_dim(alpha=170):
    arena.set_draw_rgb(0, 0, 0, alpha)
    arena.draw_filled_rectangle(0, 0, WIDTH, HEIGHT)


def draw_heading(text, y, size=40):
    draw_text(WIDTH / 2, y, text, size, TITLE_RGB, bold=True, align="center")
    ui_frame.draw_divider(WIDTH / 2, y - size * 0.85, 220)


def draw_controls_box():
    """조작법 상자 (가운데). Esc·Enter·클릭으로 닫는 건 부르는 쪽이 맡는다."""
    width, row = 560, 40
    height = 150 + row * len(CONTROLS)
    left, bottom = WIDTH / 2 - width / 2, HEIGHT / 2 - height / 2
    ui_frame.draw_panel(left, bottom, left + width, bottom + height)
    top = bottom + height
    draw_heading("조작법", top - 52, 32)
    for index, (name, keys) in enumerate(CONTROLS):
        y = top - 120 - index * row
        draw_text(WIDTH / 2 - 30, y, name, 20, TEXT_DIM, align="right")
        draw_text(WIDTH / 2 + 10, y, keys, 20, TEXT, bold=True)
    draw_text(WIDTH / 2, bottom + 32, "Esc · Enter — 닫기", 16, TEXT_DIM, align="center")


def closes_box(event):
    """조작법·확인 상자를 닫는 입력인가."""
    if event.type == pico2d.SDL_KEYDOWN:
        return event.key in (pico2d.SDLK_ESCAPE,) + CONFIRM_KEYS
    return event.type == pico2d.SDL_MOUSEBUTTONDOWN


class PauseMenu:
    """일시정지 화면. handle_event가 "resume" / "title" / "quit" 중 하나를 돌려주면 SceneManager가 따른다."""

    def __init__(self):
        self.page = "menu"  # menu / controls / confirm
        self.confirm_action = None  # 확인을 묻는 중인 결과 ("title" / "quit")
        self.menu = Menu(
            (
                ("계속하기", "resume"),
                ("조작법", "controls"),
                (lambda: "효과음 끄기" if not sfx.is_muted() else "효과음 켜기", "mute"),
                (lambda: "배경음 끄기" if not music.is_muted() else "배경음 켜기", "music"),
                ("타이틀로", "title"),
                ("게임 종료", "quit"),
            ),
            WIDTH / 2, HEIGHT / 2 + 150,
        )
        self.confirm = Menu((("아니오", "no"), ("예", "yes")), WIDTH / 2, HEIGHT / 2 - 10)

    def handle_event(self, event):
        if self.page == "controls":
            if closes_box(event):
                self.page = "menu"
                sfx.play("ui_confirm")
            return None
        if self.page == "confirm":
            if event.type == pico2d.SDL_KEYDOWN and event.key == pico2d.SDLK_ESCAPE:
                self.page = "menu"
                return None
            result = self.confirm.handle_event(event)
            if result == "yes":
                return self.confirm_action
            if result == "no":
                self.page = "menu"
            return None
        if event.type == pico2d.SDL_KEYDOWN and event.key == pico2d.SDLK_ESCAPE:
            return "resume"
        result = self.menu.handle_event(event)
        if result == "controls":
            self.page = "controls"
        elif result == "music":
            music.set_muted(not music.is_muted())
        elif result == "mute":
            sfx.set_muted(not sfx.is_muted())
            if not sfx.is_muted():
                sfx.play("ui_confirm")
        elif result in ("title", "quit"):
            self.page = "confirm"
            self.confirm_action = result
            self.confirm.selected = 0  # 기본은 "아니오" — 실수로 진행을 잃지 않게
        elif result == "resume":
            return "resume"
        return None

    def draw(self):
        draw_dim(175)
        if self.page == "controls":
            draw_controls_box()
            return
        if self.page == "confirm":
            width, height = 480, 260
            left, bottom = WIDTH / 2 - width / 2, HEIGHT / 2 - 150
            ui_frame.draw_panel(left, bottom, left + width, bottom + height)
            question = "타이틀로 돌아갈까요?" if self.confirm_action == "title" else "게임을 끝낼까요?"
            draw_text(WIDTH / 2, bottom + height - 50, question, 26, TEXT, bold=True, align="center")
            draw_text(WIDTH / 2, bottom + height - 86, "지금까지의 진행은 사라집니다", 17, TEXT_DIM, align="center")
            self.confirm.top = bottom + height - 112
            self.confirm.draw()
            return
        draw_heading("일시정지", HEIGHT / 2 + 230, 44)
        self.menu.draw()
        draw_text(WIDTH / 2, 60, "↑ ↓  선택      Enter  결정      Esc  계속하기", 16, TEXT_DIM, align="center")
