import pico2d

import sfx


class SceneManager:
    """지금 씬 하나 + 그 위에 뜨는 일시정지 화면.

    씬이 pausable(클래스 속성)이면 Esc로 일시정지 화면(ui_menu.PauseMenu)을 연다. 열려 있는 동안
    씬은 update를 받지 않아 멈춰 있고, 입력은 일시정지 화면이 모두 가져간다. pausable이 아닌 씬
    (타이틀·엔딩)은 Esc를 직접 받는다.
    """

    def __init__(self):
        self.current_scene = None
        self.pause_menu = None
        self.quit_requested = False  # GameFramework가 보고 창을 닫는다

    def change_scene(self, next_scene):
        self.pause_menu = None
        if self.current_scene is not None:
            self.current_scene.exit()

        self.current_scene = next_scene
        self.current_scene.enter()

    def handle_event(self, event):
        if self.current_scene is None:
            return
        if self.pause_menu is not None:
            self.handle_pause_event(event)
            return
        if (
            event.type == pico2d.SDL_KEYDOWN
            and event.key == pico2d.SDLK_ESCAPE
            and getattr(self.current_scene, "pausable", False)
        ):
            from ui_menu import PauseMenu

            self.pause_menu = PauseMenu()
            sfx.play("ui_pause")
            return
        self.current_scene.handle_event(event)

    def handle_pause_event(self, event):
        result = self.pause_menu.handle_event(event)
        if result == "resume":
            self.pause_menu = None
            sfx.play("ui_pause")
            # 일시정지 동안 뗀 키는 씬이 못 봤다 — 누른 채로 남지 않게 비운다
            pressed = getattr(self.current_scene, "pressed_keys", None)
            if pressed is not None:
                pressed.clear()
        elif result == "title":
            from title_scene import TitleScene

            self.change_scene(TitleScene(self))
        elif result == "quit":
            self.quit_requested = True

    def update(self, fixed_delta):
        if self.current_scene is not None and self.pause_menu is None:
            self.current_scene.update(fixed_delta)

    def draw(self):
        if self.current_scene is not None:
            self.current_scene.draw()
        if self.pause_menu is not None:
            self.pause_menu.draw()
