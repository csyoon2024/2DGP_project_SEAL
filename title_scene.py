import pico2d

import sfx
import ui_frame
from arena_scene import HEIGHT, WIDTH
from run_state import RunState
from scene_backdrop import draw_dim_arena
from ui_menu import Menu, closes_box, draw_controls_box
from ui_text import draw_text

TEXT_DIM = (110, 116, 130)
# 메뉴 첫 항목 위끝 (제목 아래)
MENU_TOP = HEIGHT / 2 - 40


class TitleScene:
    def __init__(self, scene_manager):
        self.scene_manager = scene_manager
        self.elapsed = 0.0
        self.showing_controls = False
        self.menu = Menu(
            (("게임 시작", "start"), ("조작법", "controls"), ("게임 종료", "quit")),
            WIDTH / 2, MENU_TOP,
        )

    def enter(self):
        self.elapsed = 0.0

    def exit(self):
        pass

    def handle_event(self, event):
        if self.showing_controls:
            if closes_box(event):
                self.showing_controls = False
                sfx.play("ui_confirm")
            return
        if event.type == pico2d.SDL_KEYDOWN and event.key == pico2d.SDLK_ESCAPE:
            self.quit()
            return
        result = self.menu.handle_event(event)
        if result == "start":
            self.start_run()
        elif result == "controls":
            self.showing_controls = True
        elif result == "quit":
            self.quit()

    def quit(self):
        if self.scene_manager is not None:
            self.scene_manager.quit_requested = True

    def start_run(self):
        from arena_scene import ArenaScene

        sfx.play("game_start")
        self.scene_manager.change_scene(ArenaScene(self.scene_manager, RunState()))

    def update(self, fixed_delta):
        self.elapsed += fixed_delta

    def draw(self):
        draw_dim_arena(self.elapsed)
        draw_text(WIDTH / 2, HEIGHT / 2 + 170, "봉인", 96, (240, 230, 215), bold=True, align="center")
        draw_text(WIDTH / 2, HEIGHT / 2 + 92, "S E A L", 26, (224, 28, 44), bold=True, align="center")
        ui_frame.draw_divider(WIDTH / 2, HEIGHT / 2 + 58, 240)
        self.menu.draw()
        draw_text(WIDTH / 2, 40, "↑ ↓  선택      Enter  결정      Esc  종료", 16, TEXT_DIM, align="center")
        if self.showing_controls:
            from ui_menu import draw_dim

            draw_dim(160)
            draw_controls_box()
