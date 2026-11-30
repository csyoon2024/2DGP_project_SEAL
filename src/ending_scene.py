"""엔딩 — 최종 보스(보스 3)를 봉인하면 나오는 텍스트 한 장. 아무 키나 누르면 타이틀로."""

import pico2d

import sfx

from arena_scene import HEIGHT, WIDTH
from interlude_scene import format_time
import ui_frame
from scene_backdrop import draw_dim_arena
from ui_text import draw_text

# 끝나는 순간 누르고 있던 키로 바로 넘어가지 않게 입력을 잠깐 막는다
ENDING_INPUT_DELAY = 1.2
# 글이 서서히 떠오르는 시간
ENDING_FADE_IN = 1.5

TEXT = (240, 230, 215)
TEXT_DIM = (150, 156, 170)
ACCENT = (224, 28, 44)


class EndingScene:
    def __init__(self, scene_manager, run_state):
        self.scene_manager = scene_manager
        self.run_state = run_state
        self.elapsed = 0.0

    def enter(self):
        self.elapsed = 0.0
        sfx.play("jingle_ending")

    def exit(self):
        pass

    def handle_event(self, event):
        if self.elapsed < ENDING_INPUT_DELAY:
            return
        if event.type in (pico2d.SDL_KEYDOWN, pico2d.SDL_MOUSEBUTTONDOWN):
            from title_scene import TitleScene

            self.scene_manager.change_scene(TitleScene(self.scene_manager))

    def update(self, fixed_delta):
        self.elapsed += fixed_delta

    def draw(self):
        draw_dim_arena(self.elapsed * 0.3, dim_alpha=225, sway=30.0)
        fade = min(self.elapsed / ENDING_FADE_IN, 1.0)

        def tone(rgb):
            return tuple(round(c * fade) for c in rgb)

        records = self.run_state.records if self.run_state else []
        total_time = sum(record.elapsed for record in records)
        total_hits = sum(record.hits_taken for record in records)
        skills = ", ".join(skill.name for skill in self.run_state.skills) if self.run_state else ""

        alpha = round(255 * fade)
        ui_frame.draw_panel(WIDTH / 2 - 420, HEIGHT / 2 - 170, WIDTH / 2 + 420, HEIGHT / 2 + 230, alpha=alpha)
        draw_text(WIDTH / 2, HEIGHT / 2 + 150, "마지막 봉인", 64, tone(TEXT), bold=True, align="center")
        ui_frame.draw_divider(WIDTH / 2, HEIGHT / 2 - 50, 260, alpha=alpha)  # 이야기와 기록 사이
        draw_text(WIDTH / 2, HEIGHT / 2 + 85, "S E A L E D", 22, tone(ACCENT), bold=True, align="center")
        draw_text(WIDTH / 2, HEIGHT / 2 + 20, "이어 붙인 거상마저 다시 잠들었다.", 22, tone(TEXT), align="center")
        draw_text(WIDTH / 2, HEIGHT / 2 - 15, "세 개의 봉인이 모두 닫혔다.", 22, tone(TEXT), align="center")
        draw_text(
            WIDTH / 2, HEIGHT / 2 - 100,
            f"봉인한 보스 {len(records)}   전투 시간 {format_time(total_time)}   피격 {total_hits}회",
            18, tone(TEXT_DIM), align="center",
        )
        if skills:
            draw_text(WIDTH / 2, HEIGHT / 2 - 130, f"얻은 기술: {skills}", 16, tone(TEXT_DIM), align="center")
        if self.elapsed >= ENDING_INPUT_DELAY and self.elapsed % 1.0 < 0.7:
            draw_text(WIDTH / 2, 70, "아무 키나 누르면 처음으로", 18, TEXT_DIM, align="center")
