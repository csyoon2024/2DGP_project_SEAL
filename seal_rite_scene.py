"""봉인 의식 — 보스를 잡은 직후, 사슬을 조여 봉인하는 구간 (예전 추격 구간 자리).

  - 방금 잡은 보스가 가운데에 무릎 꿇린 채 있다 (부순 부위는 부서진 그대로).
  - 보스 아래 가로 바 위를 마커가 왕복한다. 바에는 성공 구간이 하나 (라운드마다 자리가 바뀐다).
  - 버튼 하나(스페이스 또는 공격 버튼)만 쓴다. 마커가 구간 안일 때 누르면 사슬이 한 겹 감긴다.
    빗나가면 보스가 몸부림쳐 한 겹이 풀리고 같은 라운드를 다시 한다. 실패 3번이면 그대로 끝.
  - 라운드가 오를수록 구간이 좁아지고 마커가 빨라지며 보스가 저항한다
    (크게 흔들림·핵이 밝아짐, 4라운드부터 마커 속도 ±15% 흔들림, 5라운드는 화면이 미세하게 떤다).
  - 감은 겹 수가 다음 전투 시작 게이지를 유리하게 한다 (run_state.SEAL_RITE_GAUGE_BONUS).

이동·회피·레인 전환은 모두 쓰지 않는다. 방·단상·보스 스프라이트 그리기만 ArenaScene에서 빌린다.
"""

import math
import random

import pico2d

import arena_scene as arena
import boss_sprite
from arena_scene import HEIGHT, WIDTH, ArenaScene
from boss import BOSS_HOME_X
import sfx
import ui_frame
from ui_text import draw_text

# --- 라운드 ------------------------------------------------------------------
# (성공 구간 폭 — 바 전체 대비, 마커 왕복 속도 배율). 5라운드를 다 맞히면 완전 봉인
ROUNDS = ((0.22, 1.0), (0.18, 1.2), (0.14, 1.4), (0.11, 1.7), (0.08, 2.0))
# 마커 기본 속도 (바 폭/초) — 1.0배에서 끝에서 끝까지 약 1.8초, 5라운드(2.0배)도 약 0.9초.
#   0.9(1.1초, 5라운드 0.55초)는 너무 빨라 구간을 보고 누르기 전에 지나갔다
MARKER_BASE_SPEED = 0.55
# 성공 구간이 바 왼쪽 끝에 붙지 않게 (마커는 왼쪽 끝에서 출발한다 — 출발하자마자 누르는 걸 막는다)
ZONE_MIN_START = 0.12
MAX_FAILS = 3  # 실패가 이만큼 쌓이면 감긴 만큼만 인정하고 끝낸다
# 4라운드부터 마커 속도가 일정하지 않다 (±15%). 두 사인을 섞어 예측하기 어렵게 — 합의 최대가 1
WOBBLE_FROM_ROUND = 4
WOBBLE_AMOUNT = 0.15
WOBBLE_WAVES = ((0.6, 1.7), (0.4, 3.1))  # (비중, 초당 진동수)

# --- 흐름 시간 (초) ----------------------------------------------------------
INTRO_TIME = 1.0  # 시작 안내 — 마커는 멈춰 있다
RESOLVE_SUCCESS_TIME = 0.55  # 성공 뒤 사슬이 감기는 걸 보여 주는 시간 (입력 막음)
RESOLVE_FAIL_TIME = 0.80  # 실패 뒤 몸부림 — 성공보다 길게, 놓친 대가가 보이게
RESULT_TIME = 1.5  # 끝난 뒤 결과 글자
SEAL_COMPLETE_DELAY = 0.30  # 5겹째가 감긴 뒤 봉인 완료 소리까지 (조이는 소리가 먼저 들리게)

# --- 보스 ------------------------------------------------------------------
# 무릎 꿇린 모습: 발을 단상 윗면 아래로 이만큼 내리고 윗면 아래는 잘라 그린다 (다리가 묻힌다)
#   보스 스프라이트 칸 px 단위 — 그릴 때 스프라이트 배율을 곱해 보스 크기와 같이 줄어든다.
#   (예전 화면 78px·24px ÷ 그때 배율 1.29. 스프라이트를 판정 몸통 폭에 맞춰 절반으로 줄이자
#    고정 78px은 몸의 절반 가까이를 묻었다)
KNEEL_SINK_CELL = 60
KNEEL_LEAN_CELL = 19  # 몸이 한쪽으로 살짝 기운다 (기울기는 화면 px로 — 스프라이트가 각도로 바꾼다)
# 라운드별 저항: 보스 흔들림 폭(px)과 핵 밝기(0~1). 라운드가 오를수록 크게
RESIST_SHAKE_PX = {1: 1.0, 2: 2.0, 3: 3.5, 4: 5.5, 5: 8.0}
RESIST_EYE = {1: 0.15, 2: 0.30, 3: 0.50, 4: 0.70, 5: 0.95}
RESIST_SHAKE_HZ = 11.0
# 실패 몸부림: 이 폭(px)에서 시작해 RESOLVE_FAIL_TIME 동안 줄어든다. 화면도 흔들린다
STRUGGLE_SHAKE_PX = 18
STRUGGLE_SCREEN_SHAKE = (10, 0.30)
SUCCESS_SCREEN_SHAKE = (4, 0.10)
# 5라운드: 화면이 미세하게 떤다 (px)
FINAL_ROUND_TREMOR_PX = 2

# --- 사슬 ------------------------------------------------------------------
# 감긴 사슬 한 겹씩의 자리 (핵 기준 세로 오프셋, 반폭, 기울기 — 보스 배율 단위). 허리에서 어깨로
WRAPS = (
    (95, 118, 14),
    (55, 128, -14),
    (15, 132, 14),
    (-25, 130, -14),
    (-65, 122, 14),
)
WRAP_CHAIN_SCALE = 1.5  # 사슬 굵기 (결박 사슬 1.4와 비슷하게)
WRAP_DRAW_TIME = 0.25  # 새 겹이 왼쪽에서 오른쪽으로 감기는 시간
WRAP_FLASH_TIME = 0.30  # 다 감긴 겹이 하얗게 번쩍이는 시간
ANCHOR_SPREAD = 210  # 땅에 박힌 사슬 말뚝 — 보스 양옆 이만큼 (보스 배율 단위)
UNWIND_SHARDS = 10  # 풀린 겹이 흩어지는 조각 수

# --- 바 ----------------------------------------------------------------------
BAR_WIDTH = 560
BAR_HEIGHT = 16
BAR_Y = 112  # 화면 아래쪽 (보스 발치 ≈183 아래)
MARKER_HEIGHT = 40
BAR_RGB = (34, 38, 52)
BAR_EDGE_RGB = (110, 120, 150)
ZONE_RGB = (74, 158, 255)  # 플레이어 강조색 — 조준 표시와 같은 색
SUCCESS_RGB = (235, 245, 255)
FAIL_RGB = (224, 28, 44)
TEXT_RGB = (240, 230, 215)
TEXT_DIM_RGB = (150, 156, 170)


class SealRiteScene(ArenaScene):
    def __init__(self, scene_manager=None, run_state=None, record=None, boss_id=1, rng=None):
        super().__init__(scene_manager, run_state, boss_id=boss_id)
        self.record = record
        if run_state is not None:
            # 방금 끝난 전투에서 부서져 있던 부위 그대로 (finish_battle이 기록해 두었다)
            self.boss.restore_broken_parts(run_state.broken_parts_of(boss_id))
        self.rng = rng or random.Random()
        self.player_logical_x = BOSS_HOME_X  # 플레이어는 없다 — 카메라를 보스 가운데에 맞추는 용도
        self.camera_x = self.camera_target_x()

        self.round = 1
        self.wraps = 0
        self.fails = 0
        self.stage = "intro"  # intro → aim → resolve → (aim ...) → result
        self.stage_timer = INTRO_TIME
        self.elapsed = 0.0
        self.marker = 0.0
        self.marker_direction = 1
        self.zone_start = 0.0
        self.new_zone()
        self.last_success = None  # 방금 누른 결과 (바 번쩍임 색)
        self.wrap_anim = 1.0  # 새 겹이 감기는 진행도 0~1
        self.wrap_flash = 0.0
        self.struggle_timer = 0.0
        self.seal_sound_timer = None
        self.bonus = 0.0

    # --- 라운드 ---------------------------------------------------------------
    @property
    def zone_width(self):
        return ROUNDS[self.round - 1][0]

    @property
    def speed_scale(self):
        return ROUNDS[self.round - 1][1]

    def new_zone(self):
        self.zone_start = self.rng.uniform(ZONE_MIN_START, 1.0 - self.zone_width)
        self.marker = 0.0
        self.marker_direction = 1

    def marker_in_zone(self):
        return self.zone_start <= self.marker <= self.zone_start + self.zone_width

    def wobble(self):
        """4라운드부터 마커 속도 배율 (1 ± 0.15). 그 전엔 1."""
        if self.round < WOBBLE_FROM_ROUND:
            return 1.0
        wave = sum(weight * math.sin(math.tau * hz * self.elapsed) for weight, hz in WOBBLE_WAVES)
        return 1.0 + WOBBLE_AMOUNT * wave

    # --- 입력 ---------------------------------------------------------------
    def handle_event(self, event):
        # 버튼 하나만 쓴다: 스페이스 또는 공격 버튼(마우스). 이동·회피·레인 전환은 없다
        if event.type == pico2d.SDL_KEYDOWN:
            if event.key == pico2d.SDLK_SPACE:
                self.press()
            elif event.key == pico2d.SDLK_F11:
                self.debug_skip()
        elif event.type == pico2d.SDL_MOUSEBUTTONDOWN:
            self.press()

    def press(self):
        if self.stage != "aim":
            return
        if self.marker_in_zone():
            self.on_success()
        else:
            self.on_fail()

    def on_success(self):
        self.last_success = True
        self.wraps = min(self.wraps + 1, len(WRAPS))
        self.wrap_anim = 0.0
        self.wrap_flash = 0.0
        self.trigger_screen_shake(*SUCCESS_SCREEN_SHAKE)
        sfx.play("chain_tighten")
        self.stage = "resolve"
        self.stage_timer = RESOLVE_SUCCESS_TIME

    def on_fail(self):
        self.last_success = False
        self.fails += 1
        if self.wraps > 0:
            self.unwind()
        self.struggle_timer = RESOLVE_FAIL_TIME
        self.trigger_screen_shake(*STRUGGLE_SCREEN_SHAKE)
        sfx.play("chain_loosen")
        self.stage = "resolve"
        self.stage_timer = RESOLVE_FAIL_TIME

    def unwind(self):
        """맨 위 겹이 풀려 조각으로 흩어진다."""
        line = self.wrap_line(self.wraps - 1)
        self.wraps -= 1
        self.wrap_anim = 1.0
        if line is None:
            return
        (x1, y1), (x2, y2) = line
        for index in range(UNWIND_SHARDS):
            t = index / (UNWIND_SHARDS - 1)
            angle = self.fx_rng.uniform(0, math.tau)
            speed = self.fx_rng.uniform(*arena.CHAIN_SHARD_SPEED)
            self.chain_shards.append(
                {
                    "x": x1 + (x2 - x1) * t,
                    "y": y1 + (y2 - y1) * t,
                    "vx": math.cos(angle) * speed,
                    "vy": math.sin(angle) * speed + arena.CHAIN_SHARD_UPWARD,
                    "angle": self.fx_rng.uniform(0, math.tau),
                    "spin": self.fx_rng.uniform(-16, 16),
                    "life": arena.CHAIN_SHARD_LIFE * self.fx_rng.uniform(0.85, 1.0),
                    "size": self.fx_rng.uniform(*arena.CHAIN_SHARD_SIZE),
                }
            )

    def debug_skip(self):
        """디버그(F11): 지금 감긴 만큼으로 바로 결과."""
        if self.stage != "result":
            self.begin_result()

    # --- 갱신 -----------------------------------------------------------------
    def update(self, fixed_delta):
        self.elapsed += fixed_delta
        self.battle_elapsed += fixed_delta  # 보스 숨쉬기 시계
        self.update_camera(fixed_delta)
        self.update_chain_shards(fixed_delta)
        self.screen_shake_timer = max(0.0, self.screen_shake_timer - fixed_delta)
        self.screen_shake_frame += 1
        self.struggle_timer = max(0.0, self.struggle_timer - fixed_delta)
        if self.wrap_anim < 1.0:
            self.wrap_anim = min(1.0, self.wrap_anim + fixed_delta / WRAP_DRAW_TIME)
            if self.wrap_anim >= 1.0:
                self.wrap_flash = WRAP_FLASH_TIME
        else:
            self.wrap_flash = max(0.0, self.wrap_flash - fixed_delta)
        if self.seal_sound_timer is not None:
            self.seal_sound_timer -= fixed_delta
            if self.seal_sound_timer <= 0:
                self.seal_sound_timer = None
                sfx.play("seal_complete")

        if self.stage == "aim":
            step = MARKER_BASE_SPEED * self.speed_scale * self.wobble() * fixed_delta
            self.marker += self.marker_direction * step
            if self.marker >= 1.0:
                self.marker, self.marker_direction = 2.0 - self.marker, -1
            elif self.marker <= 0.0:
                self.marker, self.marker_direction = -self.marker, 1
            return
        self.stage_timer -= fixed_delta
        if self.stage_timer > 1e-9:
            return
        if self.stage == "intro":
            self.stage = "aim"
        elif self.stage == "resolve":
            self.after_resolve()
        elif self.stage == "result":
            self.finish()

    def after_resolve(self):
        if self.fails >= MAX_FAILS:
            self.begin_result()
            return
        if self.last_success:
            if self.round >= len(ROUNDS):
                self.begin_result()
                return
            self.round += 1
        # 실패면 같은 라운드를 다시 (구간 자리는 새로 뽑는다)
        self.new_zone()
        self.stage = "aim"

    def begin_result(self):
        self.stage = "result"
        self.stage_timer = RESULT_TIME
        if self.run_state is not None:
            self.bonus = self.run_state.record_seal_rite(self.wraps)
        else:
            from run_state import SEAL_RITE_GAUGE_BONUS

            self.bonus = SEAL_RITE_GAUGE_BONUS[self.wraps]
        if self.wraps >= len(WRAPS):
            self.seal_sound_timer = SEAL_COMPLETE_DELAY  # 완전 봉인은 봉인 완료 소리가 마무리 (징글 없음)
        elif self.bonus > 0:
            sfx.play("jingle_seal_good")  # 보정을 얻었다 — 올라가며 끝나는 곡
        else:
            sfx.play("jingle_seal_weak")  # 0~1겹 — 내려가며 끝나는 곡

    def finish(self):
        if self.battle_finished:
            return
        self.battle_finished = True
        if self.scene_manager is None or self.run_state is None or self.record is None:
            self.quit_requested = True
            return
        from interlude_scene import InterludeScene

        self.scene_manager.change_scene(InterludeScene(self.scene_manager, self.run_state, self.record))

    def result_text(self):
        if self.wraps >= len(WRAPS):
            return f"사슬 {self.wraps}겹 — 완전 봉인"
        if self.bonus > 0:
            return f"사슬 {self.wraps}겹 — 다음 전투 게이지 +{round(self.bonus * 100)}"
        return f"사슬 {self.wraps}겹 — 보정 없음"

    # --- 그리기 ---------------------------------------------------------------
    def resist_round(self):
        return self.round if self.stage != "result" else max(1, self.round - 1)

    def boss_shake_px(self):
        """보스 몸 흔들림 (화면 px). 라운드 저항 + 실패 몸부림."""
        amplitude = RESIST_SHAKE_PX[self.resist_round()]
        if self.wraps >= len(WRAPS) and self.stage == "result":
            amplitude = 0.0  # 완전 봉인 — 멈춘다
        struggle = STRUGGLE_SHAKE_PX * (self.struggle_timer / RESOLVE_FAIL_TIME)
        t = self.elapsed
        wave = 0.7 * math.sin(math.tau * RESIST_SHAKE_HZ * t) + 0.3 * math.sin(math.tau * 23.0 * t + 1.3)
        return (amplitude + struggle) * wave

    def draw(self):
        self.apply_view_zoom()
        # 화면 흔들림 (성공·실패) + 5라운드 미세한 떨림
        offset_x = offset_y = 0.0
        if self.screen_shake_timer > 0 and self.screen_shake_duration > 0:
            scale = self.screen_shake_timer / self.screen_shake_duration
            sign = -1 if self.screen_shake_frame % 2 else 1
            offset_x += self.screen_shake_strength * scale * sign
            offset_y += self.screen_shake_strength * 0.35 * scale * -sign
        if self.round == len(ROUNDS) and self.stage in ("aim", "resolve"):
            offset_x += FINAL_ROUND_TREMOR_PX * math.sin(self.elapsed * 97.0)
            offset_y += FINAL_ROUND_TREMOR_PX * math.sin(self.elapsed * 71.0 + 0.7)
        arena.DRAW_OFFSET_X, arena.DRAW_OFFSET_Y = round(offset_x), round(offset_y)

        arena.draw_void()
        arena.draw_room(with_floor=False)
        arena.draw_pillars(with_floor=False)
        arena.draw_back_fog()
        arena.set_room_mood(self.mood_boss_id)  # 방금 잡은 보스의 방 분위기 그대로
        arena.draw_room_mood()
        arena.draw_boss_backlight(RESIST_EYE[self.resist_round()] * 0.8, 0.0)
        arena.draw_pedestal()
        self.draw_kneeling_boss()
        self.draw_wraps()
        self.draw_chain_shards()

        arena.DRAW_OFFSET_X = arena.DRAW_OFFSET_Y = 0
        self.draw_bar()
        self.draw_hud()

    def draw_kneeling_boss(self):
        if not boss_sprite.is_available():
            return  # 스프라이트가 없으면 보스 없이 바만 (사슬도 그릴 자리가 없다)
        x, burial_y, _ = arena.boss_anchor(self.boss.position_x, 0.0, False)
        shake = self.boss_shake_px()
        eye = RESIST_EYE[self.resist_round()]
        eye = min(1.0, eye + 0.6 * (self.struggle_timer / RESOLVE_FAIL_TIME))  # 몸부림칠 때 확 밝아진다
        # 스프라이트 배율 (draw_boss_sprite와 같은 식, 평시·돌진 없음) — 무릎 깊이·기울기를 보스 크기에 맞춘다
        kind = boss_sprite.kind_for_boss(self.boss_id)
        scale = (arena.boss_desired_scale(False, 0.0) * arena.BOSS_BODY_HALF_WIDTH
                 / boss_sprite.torso_half(kind) * arena.view_zoom)
        arena.set_clip_above(burial_y)  # 단상 윗면 아래(무릎 아래)는 그리지 않는다
        try:
            self.boss_geometry = self.draw_boss_sprite(
                x + shake, burial_y - KNEEL_SINK_CELL * scale, KNEEL_LEAN_CELL * scale + shake * 1.5, 0.0, eye
            )
        finally:
            arena.clear_clip()

    def wrap_line(self, index):
        """index번째 겹의 양 끝 (pico 좌표). 보스를 아직 안 그렸으면 None."""
        geometry = self.boss_geometry
        if not geometry or "core" not in geometry:
            return None
        cx, cy, _ = geometry["core"]
        scale = geometry["scale"]
        dy, half, slant = WRAPS[index]
        y = cy - dy * scale
        return (cx - half * scale, y - slant * scale), (cx + half * scale, y + slant * scale)

    def draw_wraps(self):
        geometry = self.boss_geometry
        if not geometry or "core" not in geometry:
            return
        scale = geometry["scale"]
        # 땅의 말뚝에서 첫 겹 양 끝으로 — 보스가 단상에 묶여 있다
        if self.wraps > 0:
            (lx, ly), (rx, ry) = self.wrap_line(0)
            cx = geometry["core"][0]
            _, ground_y, _ = arena.boss_anchor(self.boss.position_x, 0.0, False)
            for end, side in (((lx, ly), -1), ((rx, ry), 1)):
                stake = (cx + side * ANCHOR_SPREAD * scale, ground_y)
                arena.draw_chain_line(*stake, *end, scale * WRAP_CHAIN_SCALE)
        for index in range(self.wraps):
            (x1, y1), (x2, y2) = self.wrap_line(index)
            newest = index == self.wraps - 1
            reach = self.wrap_anim if newest else 1.0
            if reach <= 0:
                continue
            end = (x1 + (x2 - x1) * reach, y1 + (y2 - y1) * reach)
            arena.draw_chain_line(x1, y1, *end, scale * WRAP_CHAIN_SCALE)
            if newest and reach < 1.0:
                # 감기는 끝에서 빛이 앞서 나간다
                arena.draw_radial_glow(*end, 30 * scale, 26 * scale, SUCCESS_RGB, 200)
            if newest and self.wrap_flash > 0:
                glow = self.wrap_flash / WRAP_FLASH_TIME
                mid = ((x1 + x2) / 2, (y1 + y2) / 2)
                arena.draw_radial_glow(*mid, (x2 - x1) * 0.6, 40 * scale, ZONE_RGB, round(180 * glow))

    def draw_bar(self):
        left = WIDTH / 2 - BAR_WIDTH / 2
        right = left + BAR_WIDTH
        bottom, top = BAR_Y - BAR_HEIGHT / 2, BAR_Y + BAR_HEIGHT / 2
        arena.set_draw_rgb(*BAR_RGB, 235)
        arena.draw_filled_rectangle(left, bottom, right, top)
        # 성공 구간
        zone_left = left + self.zone_start * BAR_WIDTH
        zone_right = zone_left + self.zone_width * BAR_WIDTH
        flash = self.stage == "resolve" and self.last_success
        arena.set_draw_rgb(*(SUCCESS_RGB if flash else ZONE_RGB), 255 if flash else 210)
        arena.draw_filled_rectangle(zone_left, bottom, zone_right, top)
        arena.set_draw_rgb(*BAR_EDGE_RGB, 255)
        arena.draw_rectangle(left, bottom, right, top)
        # 마커
        marker_x = left + self.marker * BAR_WIDTH
        failed = self.stage == "resolve" and self.last_success is False
        rgb = FAIL_RGB if failed else SUCCESS_RGB
        arena.set_draw_rgb(*rgb, 255)
        arena.draw_filled_rectangle(marker_x - 2, BAR_Y - MARKER_HEIGHT / 2, marker_x + 2, BAR_Y + MARKER_HEIGHT / 2)
        arena.draw_polygon(
            [(marker_x - 8, BAR_Y + MARKER_HEIGHT / 2 + 10), (marker_x + 8, BAR_Y + MARKER_HEIGHT / 2 + 10),
             (marker_x, BAR_Y + MARKER_HEIGHT / 2)],
            [rgb + (255,)] * 3,
        )

    def draw_hud(self):
        draw_text(WIDTH / 2, HEIGHT - 60, "봉인 의식", 34, TEXT_RGB, bold=True, align="center")
        ui_frame.draw_divider(WIDTH / 2, HEIGHT - 130, 200)
        draw_text(WIDTH / 2, HEIGHT - 96, "스페이스 — 표시 구간에서 사슬을 조여라", 16, TEXT_DIM_RGB, align="center")
        left = WIDTH / 2 - BAR_WIDTH / 2
        right = WIDTH / 2 + BAR_WIDTH / 2
        shown_round = min(self.round, len(ROUNDS))
        draw_text(left, BAR_Y - 40, f"라운드 {shown_round} / {len(ROUNDS)}", 16, TEXT_RGB)
        draw_text(right, BAR_Y - 40, f"실패 {self.fails} / {MAX_FAILS}", 16,
                  FAIL_RGB if self.fails else TEXT_DIM_RGB, align="right")
        # 감긴 겹: 바 가운데 아래에 고리 5개
        for index in range(len(WRAPS)):
            cx = WIDTH / 2 + (index - (len(WRAPS) - 1) / 2) * 26
            filled = index < self.wraps
            arena.set_draw_rgb(*(ZONE_RGB if filled else BAR_EDGE_RGB), 255 if filled else 140)
            if filled:
                arena.draw_filled_rectangle(cx - 8, BAR_Y - 46, cx + 8, BAR_Y - 34)
            else:
                arena.draw_rectangle(cx - 8, BAR_Y - 46, cx + 8, BAR_Y - 34)
        if self.stage == "intro":
            draw_text(WIDTH / 2, HEIGHT / 2 + 150, "사슬을 조여 봉인하라", 26, TEXT_RGB, bold=True, align="center")
        if self.stage == "result":
            fade = min(1.0, (RESULT_TIME - self.stage_timer) / 0.15)
            arena.draw_soft_panel(0, HEIGHT / 2 + 110, WIDTH, HEIGHT / 2 + 190, 24, (6, 4, 8), round(180 * fade))
            complete = self.wraps >= len(WRAPS)
            rgb = SUCCESS_RGB if complete else TEXT_RGB
            if complete:
                draw_text(WIDTH / 2 + 3, HEIGHT / 2 + 147, self.result_text(), 40, FAIL_RGB, bold=True, align="center")
            draw_text(WIDTH / 2, HEIGHT / 2 + 150, self.result_text(), 40, rgb, bold=True, align="center")
