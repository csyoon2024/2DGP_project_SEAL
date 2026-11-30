"""최종 보스전 — 3페이즈.

  1페이즈 (합류): 봉인이 풀린 보스 1·2가 최종 보스 양옆에 서서 번갈아 공격한다.
      최종 보스는 가운데서 아직 움직이지 않는다 (가슴의 핵만 켜져 있다). 이전 전투에서
      부순 부위는 부서진 채로 나온다. 게이지를 30 밀면(0.30 → 0) 끝난다.
  전환 (흡수, 2초, 조작 불가): 최종 보스가 사슬로 둘을 끌어당겨 삼키고 1.3배로 커진다.
  2·3페이즈: 예전 최종 보스전 그대로 — BossController(3)의 1·2페이즈다 (보스 로직은 그대로).

1페이즈의 교대 로직은 예전 재봉인 구간(reseal_scene.py, 지금은 쓰지 않는다)에서 가져왔다.
ArenaScene의 코드는 전부 self.boss(보스 한 마리)를 보므로, 보스마다 상태 묶음(slot)을 두고
필요한 순간에 self.boss 등을 그 보스 것으로 갈아 끼운다(focused). 평소에는 플레이어와 가까운
쪽 합류 보스가 끼워져 있어 공격·조준·부위 판정이 자연히 그 보스에 대해 동작한다.
흡수가 끝나면 최종 보스를 끼운 채 슬롯을 버리고, 그 뒤로는 ArenaScene 그대로 돈다.
"""

import math
from contextlib import contextmanager

import pico2d

import arena_scene as arena
from arena_scene import ArenaScene, logical_to_world_x
from boss import BOSS_HOME_X, BossController
import sfx

# --- 1페이즈 (합류) — 예전 재봉인 구간과 같은 값 ------------------------------------
# (보스 id, 결박 자리 논리 x). 부위 구역도 자리만큼 옮겨 간다 — 보스 1 100~400, 보스 2 500~800.
#   가운데 405~495는 어느 쪽에도 공격이 닿지 않는 틈이다 (최종 보스는 이 구간엔 맞지 않는다)
ALLY_BOSSES = ((1, 250), (2, 650))
# 패턴 간격 0.6 → 0.9초: 다음 공격이 어느 쪽에서 올지 모르므로 고개를 돌릴 시간을 더 준다
ALLY_PATTERN_GAP = 0.9
# 같은 보스가 이 횟수를 넘겨 연달아 공격하지 않는다 (2 → 3연속 금지)
ALLY_MAX_STREAK = 2
# 게이지 시작값 0.30: 단독 전투는 0.50에서 0까지 민다(목표 50). 합류 페이즈는 목표 30
ALLY_GAUGE_START = 0.30
# 플레이어는 두 보스 사이(어느 쪽 공격도 닿지 않는 틈)에서 시작한다
PLAYER_START_X = 450
# 합류 보스 크기: 두 자리 사이가 화면에서 약 330px뿐이라 원래 크기면 팔이 서로 겹친다
ALLY_DRAW_SCALE = 0.62
# 최종 보스: 흡수 뒤 1.3배로 커져 원래 크기(1.0)가 된다 — 그 전엔 1/1.3
FINAL_GROWTH = 1.3
FINAL_DORMANT_SCALE = 1.0 / FINAL_GROWTH
# 잠든 최종 보스의 핵 밝기 (0~1) — 맥동 폭. 깨어 있다는 것만 보이게 은은하게
FINAL_DORMANT_EYE = 0.55
FINAL_DORMANT_EYE_PULSE = 0.15
# 잠든 최종 보스의 불투명도 — 어두운 뒷벽에 반쯤 묻혀 앞의 두 보스가 먼저 읽힌다.
#   핵 발광은 따로 그려지므로 "눈만 켜져 있는" 모습이 된다. 흡수 동안 255로 차오른다
FINAL_DORMANT_ALPHA = 140

# --- 흡수 (페이즈 전환) — 전투에서 가장 큰 연출 ---------------------------------------
ABSORB_TIME = 2.0  # 전체 길이. 이동안 조작 불가 (공격도 오지 않는다)
ABSORB_CHAIN_TIME = 0.35  # 최종 보스의 핵에서 사슬이 양옆 보스로 뻗어 감기는 시간
ABSORB_MERGE_AT = 1.35  # 끌려온 둘이 최종 보스에 닿는 순간 (chain_wind.wav 길이와 같다)
ABSORB_GROW_TIME = 0.45  # 닿은 뒤 최종 보스가 1.3배로 커지는 시간
ABSORB_GROW_OVERSHOOT = 1.70  # 커질 때 살짝 넘쳤다 돌아오는 정도 (back-out 이징 계수)
ABSORB_ALLY_END_SCALE = 0.15  # 끌려오며 줄어드는 끝 크기 (처음의 15%)
ABSORB_PULL_SHAKE = (3, 12)  # 끌어당기는 동안 흔들림이 이 범위(px)에서 점점 커진다
ABSORB_MERGE_SHAKE = (30, 0.60)  # 닿는 순간 — 부위 파괴(18)·장갑 파괴(22)보다 크게
ABSORB_FLASH_ALPHA = 235  # 닿는 순간 화면 전체 흰 플래시 (부위 파괴 128보다 훨씬 진하게)
ABSORB_FLASH_TIME = 0.50
ABSORB_FINAL_WHITE_TIME = 0.40  # 최종 보스가 하얗게 달아올랐다 식는 시간
ABSORB_CHAIN_WIDTH = 2.2  # 끌어당기는 사슬 굵기 (보스 배율 단위 — 결박 사슬 1.4보다 굵게)
ABSORB_BANNER = ["봉인 흡수", "두 거상이 하나가 되었다"]

ALLY_INDICES = (0, 1)
FINAL_INDEX = 2

# 보스마다 따로 가지는 상태 — focused가 self의 같은 이름 속성과 주고받는다
SLOT_FIELDS = (
    "boss", "boss_id", "boss_geometry", "boss_eye_screen", "boss_hit_timer", "regen_fx", "part_fx",
    "boss_draw_scale", "boss_draw_alpha", "boss_draw_white", "aim_memory",
)


def smoothstep(t):
    t = max(0.0, min(t, 1.0))
    return t * t * (3.0 - 2.0 * t)


def back_out(t, overshoot=ABSORB_GROW_OVERSHOOT):
    """0 → 1, 끝에서 살짝 넘쳤다 돌아온다."""
    t = max(0.0, min(t, 1.0)) - 1.0
    return 1.0 + (overshoot + 1.0) * t * t * t + overshoot * t * t


class FinalBossScene(ArenaScene):
    def __init__(self, scene_manager=None, run_state=None):
        super().__init__(scene_manager, run_state, boss_id=3)
        self.stage = "allies"  # allies → absorb → final
        self.slots = []
        for boss_id, home_x in ALLY_BOSSES:
            boss = BossController(boss_id, home_x=home_x)
            boss.PATTERN_GAP = ALLY_PATTERN_GAP
            broken = tuple(run_state.broken_parts_of(boss_id)) if run_state else ()
            if boss.has_armor():
                # 보스 2의 장갑은 이전 전투에서 반드시 부쉈다 (그래야 이길 수 있다) — 핵이 드러난 채로
                broken += ("armor",)
            boss.restore_broken_parts(broken)
            boss.reset_for_phase(1)
            self.slots.append(self.new_slot(boss, boss_id, ALLY_DRAW_SCALE))
        # 최종 보스 — ArenaScene이 만든 self.boss. 이 페이즈 동안은 갱신하지 않는다 (잠들어 있다)
        self.slots.append(self.new_slot(self.boss, 3, FINAL_DORMANT_SCALE, FINAL_DORMANT_ALPHA))
        self.focus_index = FINAL_INDEX
        self._load(ALLY_INDICES[0])

        self.seal_gauge.set_debug_value(ALLY_GAUGE_START)
        self.player_logical_x = PLAYER_START_X
        self.camera_x = self.camera_target_x()
        self.apply_view_zoom()

        # 교대: 지금 공격 중인 합류 보스(slot 번호, 없으면 None), 다음 공격까지 남은 보스 시간,
        #   마지막으로 공격한 보스와 그 보스의 연속 횟수
        self.attacker = None
        self.turn_timer = ALLY_PATTERN_GAP
        self.last_attacker = None
        self.streak = 0
        # 흡수 연출 경과 시간, 흰 화면 플래시 남은 시간, 끌려오기 전 합류 보스 자리
        self.absorb_elapsed = 0.0
        self.absorb_flash_timer = 0.0
        self.absorb_merged = False
        self.ally_home_x = [x for _, x in ALLY_BOSSES]

    def new_slot(self, boss, boss_id, draw_scale, draw_alpha=255):
        return {
            "boss": boss,
            "boss_id": boss_id,
            "boss_geometry": None,
            "boss_eye_screen": self.boss_eye_screen,
            "boss_hit_timer": 0.0,
            "regen_fx": {},
            "part_fx": {},
            "boss_draw_scale": draw_scale,
            "boss_draw_alpha": draw_alpha,
            "boss_draw_white": 0,
            "aim_memory": None,  # 보스마다 따로 — 노리던 부위 기억 (히스테리시스)
        }

    # --- 보스 갈아 끼우기 ------------------------------------------------------
    def _store(self):
        slot = self.slots[self.focus_index]
        for name in SLOT_FIELDS:
            slot[name] = getattr(self, name)

    def _load(self, index):
        self.focus_index = index
        for name in SLOT_FIELDS:
            setattr(self, name, self.slots[index][name])

    def set_focus(self, index):
        self._store()
        self._load(index)

    @contextmanager
    def focused(self, index):
        previous = self.focus_index
        self.set_focus(index)
        try:
            yield self.boss
        finally:
            self.set_focus(previous)

    def nearest_index(self):
        """플레이어와 가까운 쪽 합류 보스 (공격·조준 대상). 가운데(450)가 경계."""
        return min(
            ALLY_INDICES,
            key=lambda index: abs(self.player_logical_x - self.slots[index]["boss"].position_x),
        )

    @property
    def multi_boss(self):
        return self.stage != "final"

    def display_phase(self):
        return 1 if self.multi_boss else self.boss_phase + 1

    # --- 입력 -----------------------------------------------------------------
    def handle_event(self, event):
        if self.stage == "absorb":
            # 조작 불가. 떼는 키만 받아 누른 키 목록이 꼬이지 않게 한다
            if event.type == pico2d.SDL_KEYUP:
                self.pressed_keys.discard(event.key)
            return
        super().handle_event(event)

    # --- 갱신 -----------------------------------------------------------------
    def update(self, fixed_delta):
        if not self.multi_boss:
            super().update(fixed_delta)
            return
        # 흡수 중엔 최종 보스를 끼워 둔다 (합류 보스 슬롯은 연출 값을 직접 바꾼다)
        self.set_focus(FINAL_INDEX if self.stage == "absorb" else self.nearest_index())
        # 끼워지지 않은 보스의 피격 번쩍임도 꺼지게 한다 (끼워진 쪽은 ArenaScene.update가 줄인다)
        for index, slot in enumerate(self.slots):
            if index != self.focus_index:
                slot["boss_hit_timer"] = max(0.0, slot["boss_hit_timer"] - fixed_delta)
                self.tick_part_fx(slot["part_fx"], fixed_delta)
        if self.stage == "absorb":
            self.update_absorb(fixed_delta)
        else:
            super().update(fixed_delta)

    def update_gauge(self, fixed_delta):
        if not self.multi_boss:
            super().update_gauge(fixed_delta)
            return
        # 게이지 하나를 두 보스가 같이 민다. 장갑이 없으니 누수는 단독 전투 그대로
        self.seal_gauge.leak_scale = 1.0
        self.seal_gauge.update(fixed_delta)
        for index in ALLY_INDICES:
            self.slots[index]["boss"].set_awakened(self.boss_should_awaken())

    def update_encounter(self, fixed_delta):
        if not self.multi_boss:
            super().update_encounter(fixed_delta)
            return
        self.consume_debug_phase_jump()  # 합류 페이즈는 하나뿐이다 (F5 무시)
        boss_delta = fixed_delta * arena.BOSS_TEST_SPEED
        self.advance_turn(boss_delta)
        for index in ALLY_INDICES:
            with self.focused(index) as boss:
                attacking = index == self.attacker
                if not attacking and boss.state == "rest":
                    # 차례가 아닌 보스는 쉬는 자세로 붙잡아 둔다 (스스로 패턴을 시작하지 못하게)
                    boss.timer = max(boss.timer, boss_delta + 1.0)
                forced_pattern = None
                if attacking and boss.state == "rest" and boss.timer <= boss_delta:
                    forced_pattern = self.consume_debug_forced_pattern()
                attacks = boss.update(
                    boss_delta,
                    self.boss_phase,
                    self.player_lane,
                    self.player_logical_x,
                    self.debug_pattern_rng,
                    forced_pattern,
                )
                self.cue_boss_telegraph(boss)
                self.handle_boss_attacks(attacks)
                if attacking and boss.state == "rest":
                    # 패턴이 끝났다 (후경직까지, 또는 팔이 부서져 취소) — 다음 차례까지 0.9초
                    self.attacker = None
                    self.turn_timer = ALLY_PATTERN_GAP

        if self.player_health <= 0:
            self.restart_current_phase()
        elif self.seal_gauge.player_won:
            self.begin_absorb()

    def advance_turn(self, boss_delta):
        """공격 중인 보스가 없으면 간격을 세고, 다 차면 다음 공격할 보스를 무작위로 고른다."""
        if self.attacker is not None:
            return
        self.turn_timer -= boss_delta
        if self.turn_timer > 1e-9:
            return
        candidates = list(ALLY_INDICES)
        if self.streak >= ALLY_MAX_STREAK:
            candidates.remove(self.last_attacker)
        choice = self.debug_pattern_rng.choice(candidates)
        self.streak = self.streak + 1 if choice == self.last_attacker else 1
        self.last_attacker = choice
        self.attacker = choice
        # 쉬는 시계를 0으로 — 이번 프레임 update에서 바로 패턴(예고)을 시작한다
        self.slots[choice]["boss"].timer = 0.0

    def restart_current_phase(self):
        super().restart_current_phase()
        if not self.multi_boss:
            return
        self.player_logical_x = PLAYER_START_X
        for index in ALLY_INDICES:
            boss = self.slots[index]["boss"]
            boss.reset_for_phase(self.boss_phase)
            boss.set_awakened(self.boss_should_awaken())
        self.attacker = None
        self.turn_timer = ALLY_PATTERN_GAP

    # --- 흡수 ----------------------------------------------------------------
    def begin_absorb(self):
        """게이지 30을 다 밀었다 — 최종 보스가 둘을 흡수한다. 공격은 모두 거두고 조작을 막는다."""
        self.stage = "absorb"
        self.absorb_elapsed = 0.0
        self.absorb_merged = False
        self.attacker = None
        for index in ALLY_INDICES:
            self.slots[index]["boss"].reset_for_phase(self.boss_phase)
        # 하던 동작은 그 자리에서 끝낸다 (전환 중이면 도착한 것으로)
        if self.lane_transition_target is not None:
            self.player_lane = self.lane_transition_target
        self.lane_transition_target = None
        self.lane_transition_elapsed = 0.0
        self.attack_type = None
        self.attack_elapsed = 0.0
        self.attack_hit_registered = False
        self.dodge_direction = 0
        self.dodge_elapsed = 0.0
        self.pressed_keys.clear()
        self.hitstop_timer = 0.0
        sfx.play("chain_wind")

    def absorb_pull(self):
        """끌려오는 진행도 0~1 (사슬이 다 감긴 뒤부터 닿는 순간까지, 점점 빨라진다)."""
        t = (self.absorb_elapsed - ABSORB_CHAIN_TIME) / (ABSORB_MERGE_AT - ABSORB_CHAIN_TIME)
        t = max(0.0, min(t, 1.0))
        return t ** 2.2

    def update_absorb(self, fixed_delta):
        """흡수 연출만 돈다 — 게임 로직(보스 패턴·게이지·판정)은 멈춰 있다."""
        self.update_camera(fixed_delta)
        self.update_momentum_fx(fixed_delta)
        self.update_player_animation(0.0)
        self.battle_elapsed += fixed_delta  # 전투 기록에는 연출 시간도 들어간다
        self.break_flash_timer = max(0.0, self.break_flash_timer - fixed_delta)
        self.seal_banner_timer = max(0.0, self.seal_banner_timer - fixed_delta)
        self.screen_shake_timer = max(0.0, self.screen_shake_timer - fixed_delta)
        self.impact_flash_timer = max(0.0, self.impact_flash_timer - fixed_delta)
        self.absorb_flash_timer = max(0.0, self.absorb_flash_timer - fixed_delta)
        self.screen_shake_frame += 1
        self.absorb_elapsed += fixed_delta
        elapsed = self.absorb_elapsed

        pull = self.absorb_pull()
        if not self.absorb_merged:
            # 끌어당기는 동안: 둘이 가운데로 미끄러지며 줄고 하얗게 타고, 화면이 점점 세게 떤다
            for index, home_x in zip(ALLY_INDICES, self.ally_home_x):
                slot = self.slots[index]
                slot["boss"].position_x = home_x + (BOSS_HOME_X - home_x) * pull
                slot["boss_draw_scale"] = ALLY_DRAW_SCALE * (1.0 - (1.0 - ABSORB_ALLY_END_SCALE) * pull)
                slot["boss_draw_white"] = round(230 * min(1.0, pull * 1.3))
            low, high = ABSORB_PULL_SHAKE
            if elapsed >= ABSORB_CHAIN_TIME * 0.5:
                self.trigger_screen_shake(round(low + (high - low) * pull), 0.12)
            # 최종 보스는 끌어당기며 살짝 부푼다 (닿는 순간 크게 커질 예고)
            self.boss_draw_scale = FINAL_DORMANT_SCALE * (1.0 + 0.04 * pull)
            self.boss_draw_white = round(90 * pull)
            wake = smoothstep(elapsed / ABSORB_MERGE_AT)
            self.boss_draw_alpha = round(FINAL_DORMANT_ALPHA + (255 - FINAL_DORMANT_ALPHA) * wake)
            if elapsed >= ABSORB_MERGE_AT - 1e-9:
                self.on_absorb_merge()
        else:
            grow = back_out((elapsed - ABSORB_MERGE_AT) / ABSORB_GROW_TIME)
            self.boss_draw_scale = FINAL_DORMANT_SCALE + (1.0 - FINAL_DORMANT_SCALE) * grow
            cool = max(0.0, 1.0 - (elapsed - ABSORB_MERGE_AT) / ABSORB_FINAL_WHITE_TIME)
            self.boss_draw_white = round(255 * cool)
            self.boss_draw_alpha = 255
        if elapsed >= ABSORB_TIME - 1e-9:
            self.finish_absorb()

    def on_absorb_merge(self):
        """둘이 최종 보스에 닿는 순간: 흰 플래시, 가장 큰 흔들림, 쾅, 글자."""
        self.absorb_merged = True
        self.absorb_flash_timer = ABSORB_FLASH_TIME
        self.trigger_screen_shake(*ABSORB_MERGE_SHAKE)
        sfx.play("part_break")
        self.show_seal_banner(list(ABSORB_BANNER))
        # 흩어지는 사슬 조각 — 합류 보스 자리(가운데)에서 사방으로
        geometry = self.boss_geometry or {}  # 흡수 중엔 최종 보스가 끼워져 있다
        if "core" in geometry:
            x, y, _ = geometry["core"]
            for _ in range(28):
                angle = self.fx_rng.uniform(0, math.tau)
                speed = self.fx_rng.uniform(260, 680)
                self.chain_shards.append(
                    {
                        "x": x, "y": y,
                        "vx": math.cos(angle) * speed,
                        "vy": math.sin(angle) * speed + arena.CHAIN_SHARD_UPWARD,
                        "angle": self.fx_rng.uniform(0, math.tau),
                        "spin": self.fx_rng.uniform(-16, 16),
                        "life": arena.CHAIN_SHARD_LIFE * self.fx_rng.uniform(0.85, 1.0),
                        "size": self.fx_rng.uniform(*arena.CHAIN_SHARD_SIZE),
                    }
                )

    def finish_absorb(self):
        """흡수 끝 — 최종 보스 혼자 남는다. 여기부터는 예전 최종 보스전(2·3페이즈) 그대로."""
        self.set_focus(FINAL_INDEX)
        self.slots = None
        self.stage = "final"
        self.boss_draw_scale = 1.0
        self.boss_draw_alpha = 255
        self.boss_draw_white = 0
        self.boss_phase = 1
        self.debug_phase = 1
        # 단독 전투처럼 0.50에서 다시 시작한다 (BossController 3의 1페이즈 = 화면의 2페이즈)
        self.seal_gauge = self.new_seal_gauge()
        self.seal_gauge.set_phase(1)
        self.boss.reset_for_phase(1)
        self.boss.set_awakened(self.boss_should_awaken())

    # --- 판정 ----------------------------------------------------------------
    def aimed_part(self):
        if not self.multi_boss:
            return super().aimed_part()
        # 조준 표시는 플레이어와 가까운 쪽 합류 보스에만 (최종 보스는 이 페이즈에 맞지 않는다)
        if self.stage != "allies" or self.focus_index != self.nearest_index():
            return None
        return super().aimed_part()

    def draw_aim_foot_marker(self):
        if not self.multi_boss:
            super().draw_aim_foot_marker()
            return
        if self.stage == "allies":
            with self.focused(self.nearest_index()):  # 노리는 건 가까운 쪽 합류 보스
                super().draw_aim_foot_marker()

    def boss_homing_head(self):
        if self.multi_boss and self.focus_index == FINAL_INDEX:
            # 잠든 최종 보스: 머리는 그대로, 핵만 은은하게 맥동. 흡수 중엔 점점 밝아진다
            pulse = 0.5 + 0.5 * math.sin(self.battle_elapsed * 2.4)
            eye = FINAL_DORMANT_EYE + FINAL_DORMANT_EYE_PULSE * pulse
            if self.stage == "absorb":
                eye += (1.0 - eye) * smoothstep(self.absorb_elapsed / ABSORB_MERGE_AT)
            return 0.0, eye
        return super().boss_homing_head()

    # --- 디버그 ----------------------------------------------------------------
    def debug_skip(self):
        if self.stage == "allies":
            self.begin_absorb()
        elif self.stage == "final":
            super().debug_skip()

    def switch_boss(self, boss_id):
        if not self.multi_boss:
            super().switch_boss(boss_id)  # 합류·흡수 중엔 F10 보스 바꾸기를 막는다

    # --- 그리기 ---------------------------------------------------------------
    def draw_boss_backdrop(self):
        if not self.multi_boss:
            super().draw_boss_backdrop()
            return
        # 최종 보스 뒤 역광은 흡수가 진행될수록 붉어진다
        awaken = smoothstep(self.absorb_elapsed / ABSORB_MERGE_AT) if self.stage == "absorb" else 0.0
        arena.draw_boss_backlight(awaken, 0.0)
        if self.stage == "allies" or not self.absorb_merged:
            for index in ALLY_INDICES:
                with self.focused(index):
                    arena.draw_boss_backlight(
                        self.boss_awaken_visual() * (1.0 - self.absorb_pull()),
                        logical_to_world_x(self.boss.position_x),
                    )

    def draw_boss(self):
        if not self.multi_boss:
            super().draw_boss()
            return
        # 최종 보스를 먼저(뒤에), 합류 보스를 그 앞에 그린다
        with self.focused(FINAL_INDEX):
            saved = self.battle_elapsed
            self.battle_elapsed = 0.0  # 숨쉬기 시계를 멈춘다 — 잠든 채 움직이지 않는다
            try:
                super().draw_boss()
            finally:
                self.battle_elapsed = saved
        if self.absorb_merged:
            return
        for index in ALLY_INDICES:
            with self.focused(index):
                super().draw_boss()

    def draw_boss_attacks(self):
        if not self.multi_boss:
            super().draw_boss_attacks()
            return
        if self.stage == "allies":
            for index in ALLY_INDICES:
                with self.focused(index):
                    super().draw_boss_attacks()
            return
        if not self.absorb_merged:
            self.draw_absorb_chains()

    def draw_absorb_chains(self):
        """최종 보스의 핵에서 양옆 보스의 핵으로 사슬이 뻗어 감기고, 둘을 끌어당긴다."""
        final = self.slots[FINAL_INDEX]["boss_geometry"]
        if not final or "core" not in final:
            return
        fx, fy, _ = final["core"]
        reach = smoothstep(self.absorb_elapsed / ABSORB_CHAIN_TIME)
        for index in ALLY_INDICES:
            geometry = self.slots[index]["boss_geometry"]
            if not geometry or "core" not in geometry:
                continue
            tx, ty, _ = geometry["core"]
            end = (fx + (tx - fx) * reach, fy + (ty - fy) * reach)
            arena.draw_chain_line(fx, fy, *end, final["scale"] * ABSORB_CHAIN_WIDTH)
            # 사슬을 따라 붉은 빛이 흐른다 — 끌어당기는 힘
            glow = 0.4 + 0.6 * self.absorb_pull()
            arena.draw_radial_glow(*end, 26 * glow, 22 * glow, arena.SEAL_BANNER_ACCENT_RGB, round(160 * glow))

    def draw_break_screen_flash(self):
        super().draw_break_screen_flash()
        if self.absorb_flash_timer <= 0:
            return
        t = self.absorb_flash_timer / ABSORB_FLASH_TIME
        arena.set_draw_rgb(255, 255, 255, round(ABSORB_FLASH_ALPHA * t * t))
        arena.draw_filled_rectangle(0, 0, arena.WIDTH, arena.HEIGHT)

    def draw_boss_status(self):
        if not self.multi_boss:
            super().draw_boss_status()
            return
        if not self.ensure_debug_font():
            return
        if self.stage == "absorb":
            status = "FINAL P1  ABSORB"
        else:
            # 게이지 바(x 360~) 왼쪽에 들어가게 짧게: 공격 중인 보스에 > 표시
            labels = []
            for index in ALLY_INDICES:
                slot = self.slots[index]
                boss = slot["boss"]
                pattern = boss.current_pattern.upper() if boss.current_pattern else "-"
                marker = ">" if index == self.attacker else " "
                labels.append(f"{marker}B{slot['boss_id']} {pattern}")
            status = f"FINAL P1 {' '.join(labels)}"
        self.debug_font.draw(24, arena.HEIGHT - 40, status, (240, 230, 215))
