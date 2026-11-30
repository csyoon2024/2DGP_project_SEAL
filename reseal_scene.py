"""재봉인 — 보스 2와 최종 보스 사이의 짧은 2대1 전투. (지금은 쓰지 않는다)

이 구간은 최종 보스전의 1페이즈로 옮겨 갔다 (final_boss_scene.py). 어디서도 이 씬으로
전환하지 않는다 — 파일만 참고용으로 남겨 둔다.

앞서 봉인한 보스 1·2가 함께 깨어난다. 전투 코드는 ArenaScene을 그대로 쓰고, 새로 하는 일은
보스 컨트롤러 둘을 돌리는 것과 둘이 번갈아 공격하게 하는 교대 로직뿐이다.

ArenaScene의 코드는 전부 self.boss(보스 한 마리)를 본다. 그래서 보스마다 상태 묶음(slot)을
두고, 필요한 순간에 self.boss 등을 그 보스 것으로 갈아 끼운다(focused). 평소에는 플레이어와
가까운 쪽 보스가 끼워져 있다 — 공격·조준·부위 판정이 자연히 그 보스에 대해 동작한다.
"""

import math
from contextlib import contextmanager

import arena_scene as arena
from arena_scene import ArenaScene, logical_to_world_x
from boss import BossController
import sfx

# (보스 id, 결박 자리 논리 x). 부위 구역도 자리만큼 옮겨 간다 — 보스 1 100~400, 보스 2 500~800.
#   가운데 405~495는 어느 쪽에도 공격이 닿지 않는 틈이다
RESEAL_BOSSES = ((1, 250), (2, 650))
# 패턴 간격 0.6 → 0.9초: 한 보스의 패턴이 끝나고 다음 예고가 뜨기까지. 다음 공격이 어느 쪽에서
#   올지 모르므로 단독 전투보다 고개를 돌릴 시간을 더 준다
RESEAL_PATTERN_GAP = 0.9
# 같은 보스가 이 횟수를 넘겨 연달아 공격하지 않는다 (2 → 3연속 금지)
RESEAL_MAX_STREAK = 2
# 게이지 시작값 0.30: 단독 전투는 0.50에서 출발해 0까지 민다(목표 50). 이 구간은 목표 30
RESEAL_GAUGE_START = 0.30
# 플레이어는 두 보스 사이(어느 쪽 공격도 닿지 않는 틈)에서 시작한다
RESEAL_PLAYER_START_X = 450
# 보스 크기 배율: 두 보스 자리 사이가 화면에서 약 330px뿐이라 원래 크기면 팔이 서로 겹친다
RESEAL_BOSS_DRAW_SCALE = 0.62
# 다시 봉인되는 연출 길이(초). 끝나면 암전 없이 바로 최종 보스전으로 넘어간다
RESEAL_SEAL_TIME = 1.2
RESEAL_SEAL_SHAKE = (16, 0.35)

# 최종 보스전으로 그대로 넘기는 플레이어 상태 — 위치·레인·동작·입력이 이어져 끊김이 없다.
#   체력은 넘기지 않는다: 보스전은 늘 체력이 가득 찬 채 시작한다 (추격 구간 뒤와 같은 규칙).
#   전투 시간·피격 수는 넘겨서 최종 보스 기록에 이 구간까지 포함한다 (기록상 한 전투)
CARRY_FIELDS = (
    "player_lane", "player_logical_x", "facing_direction", "momentum",
    "lane_transition_target", "lane_transition_elapsed", "lane_switch_cooldown",
    "dodge_direction", "dodge_elapsed", "dodge_cooldown", "invulnerability_timer",
    "attack_type", "attack_elapsed", "attack_hit_registered", "attack_count", "attack_visual_count",
    "attack_visual_duration", "player_animation", "player_anim_time", "run_skip_intro",
    "view_zoom", "view_zoom_from", "view_zoom_to", "view_zoom_elapsed", "camera_x",
    "battle_elapsed", "hits_taken", "momentum_shards", "momentum_flash_timer",
    "debug_panel_visible", "debug_hitboxes_visible", "debug_invulnerability_enabled",
)

# 보스마다 따로 가지는 상태 — focused가 self의 같은 이름 속성과 주고받는다
SLOT_FIELDS = ("boss", "boss_id", "boss_geometry", "boss_eye_screen", "boss_hit_timer", "regen_fx", "part_fx")


class ReSealScene(ArenaScene):
    def __init__(self, scene_manager=None, run_state=None):
        super().__init__(scene_manager, run_state, boss_id=RESEAL_BOSSES[0][0])
        self.slots = []
        for boss_id, home_x in RESEAL_BOSSES:
            boss = BossController(boss_id, home_x=home_x)
            boss.PATTERN_GAP = RESEAL_PATTERN_GAP
            broken = tuple(run_state.broken_parts_of(boss_id)) if run_state else ()
            if boss.has_armor():
                # 보스 2의 장갑은 이전 전투에서 반드시 부쉈다 (그래야 이길 수 있다) — 핵이 드러난 채로
                broken += ("armor",)
            boss.restore_broken_parts(broken)
            boss.reset_for_phase(1)
            self.slots.append(
                {
                    "boss": boss,
                    "boss_id": boss_id,
                    "boss_geometry": None,
                    "boss_eye_screen": self.boss_eye_screen,
                    "boss_hit_timer": 0.0,
                    "regen_fx": {},
                    "part_fx": {},
                }
            )
        self.focus_index = 0
        self._load(0)

        self.seal_gauge.set_debug_value(RESEAL_GAUGE_START)
        self.player_logical_x = RESEAL_PLAYER_START_X
        self.camera_x = self.camera_target_x()
        self.apply_view_zoom()
        self.boss_draw_scale = RESEAL_BOSS_DRAW_SCALE

        # 교대: 지금 공격 중인 보스(slot 번호, 없으면 None), 다음 공격까지 남은 보스 시간,
        #   마지막으로 공격한 보스와 그 보스의 연속 횟수
        self.attacker = None
        self.turn_timer = RESEAL_PATTERN_GAP
        self.last_attacker = None
        self.streak = 0
        # 둘 다 다시 봉인된 뒤 연출 시간 (None이면 아직 싸우는 중)
        self.seal_elapsed = None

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
        """플레이어와 가까운 쪽 보스 (공격·조준 대상). 가운데(450)가 경계."""
        return min(
            range(len(self.slots)),
            key=lambda index: abs(self.player_logical_x - self.slots[index]["boss"].position_x),
        )

    @property
    def resealed(self):
        return self.seal_elapsed is not None

    # --- 갱신 -----------------------------------------------------------------
    def update(self, fixed_delta):
        self.set_focus(self.nearest_index())
        # 끼워지지 않은 보스의 피격 번쩍임도 꺼지게 한다 (끼워진 쪽은 ArenaScene.update가 줄인다)
        for index, slot in enumerate(self.slots):
            if index != self.focus_index:
                slot["boss_hit_timer"] = max(0.0, slot["boss_hit_timer"] - fixed_delta)
                self.tick_part_fx(slot["part_fx"], fixed_delta)
        super().update(fixed_delta)
        if self.resealed:
            self.seal_elapsed += fixed_delta
            if self.seal_elapsed >= RESEAL_SEAL_TIME and not self.battle_finished:
                self.finish_battle()

    def update_gauge(self, fixed_delta):
        """게이지 하나를 두 보스가 같이 민다. 장갑이 없으니 누수는 단독 전투 그대로."""
        if self.resealed:
            return
        self.seal_gauge.leak_scale = 1.0
        self.seal_gauge.update(fixed_delta)
        for slot in self.slots:
            slot["boss"].set_awakened(self.boss_should_awaken())

    def update_encounter(self, fixed_delta):
        if self.resealed:
            return
        self.consume_debug_phase_jump()  # 이 구간엔 페이즈가 하나뿐이다 (F5 무시)
        boss_delta = fixed_delta * arena.BOSS_TEST_SPEED
        self.advance_turn(boss_delta)
        for index in range(len(self.slots)):
            with self.focused(index) as boss:
                for name in boss.tick_regen(fixed_delta, self.boss_phase):
                    self.on_part_regenerated(name)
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
                    self.turn_timer = RESEAL_PATTERN_GAP

        if self.player_health <= 0:
            self.restart_current_phase()
        elif self.seal_gauge.player_won:
            self.begin_seal()

    def advance_turn(self, boss_delta):
        """공격 중인 보스가 없으면 간격을 세고, 다 차면 다음 공격할 보스를 무작위로 고른다."""
        if self.attacker is not None:
            return
        self.turn_timer -= boss_delta
        if self.turn_timer > 1e-9:
            return
        candidates = list(range(len(self.slots)))
        if self.streak >= RESEAL_MAX_STREAK:
            candidates.remove(self.last_attacker)
        choice = self.debug_pattern_rng.choice(candidates)
        self.streak = self.streak + 1 if choice == self.last_attacker else 1
        self.last_attacker = choice
        self.attacker = choice
        # 쉬는 시계를 0으로 — 이번 프레임 update에서 바로 패턴(예고)을 시작한다
        self.slots[choice]["boss"].timer = 0.0

    def restart_current_phase(self):
        super().restart_current_phase()
        self.player_logical_x = RESEAL_PLAYER_START_X
        for slot in self.slots:
            slot["boss"].reset_for_phase(self.boss_phase)
            slot["boss"].set_awakened(self.boss_should_awaken())
        self.attacker = None
        self.turn_timer = RESEAL_PATTERN_GAP

    def begin_seal(self):
        """게이지를 끝까지 밀었다 — 둘이 다시 봉인된다. 공격은 모두 거둔다."""
        self.seal_elapsed = 0.0
        self.attacker = None
        for slot in self.slots:
            slot["boss"].reset_for_phase(self.boss_phase)
        self.trigger_screen_shake(*RESEAL_SEAL_SHAKE)
        sfx.play("seal_complete")

    def resolve_attack_hit(self):
        if self.resealed:
            return False
        return super().resolve_attack_hit()

    def aimed_part(self):
        # 조준 표시는 플레이어와 가까운 쪽 보스에만
        if self.resealed or self.focus_index != self.nearest_index():
            return None
        return super().aimed_part()

    # --- 디버그 ----------------------------------------------------------------
    def debug_skip(self):
        if not self.resealed:
            self.begin_seal()

    def switch_boss(self, boss_id):
        pass  # F10 보스 바꾸기는 단독 전투 전용

    # --- 그리기 ---------------------------------------------------------------
    def draw_boss_backdrop(self):
        for slot in self.slots:
            arena.draw_boss_backlight(
                self.boss_awaken_visual(), logical_to_world_x(slot["boss"].position_x)
            )

    def draw_boss(self):
        for index in range(len(self.slots)):
            with self.focused(index):
                if self.resealed:
                    self.draw_sealing_boss()
                else:
                    super().draw_boss()

    def draw_sealing_boss(self):
        """다시 봉인되는 보스: 잿빛으로 굳고, 땅에서 사슬이 핵으로 감겨 오르며 흐려진다."""
        t = min(self.seal_elapsed / RESEAL_SEAL_TIME, 1.0)
        fade = max(0.0, (t - 0.45) / 0.55)
        self.boss_defeated = True  # 잿빛 색 (그리기에만 — update는 seal_elapsed로 판정)
        alpha = round(255 * (1.0 - fade * fade * (3.0 - 2.0 * fade)))
        self.boss_draw_alpha = alpha
        try:
            super().draw_boss()
        finally:
            self.boss_defeated = False
            self.boss_draw_alpha = 255
        geometry = self.boss_geometry
        if not geometry or geometry.get("layout") is None:
            return
        core_x, core_y, _ = geometry["core"]
        grow = min(t / 0.4, 1.0)
        for name in ("arm_l", "arm_r"):
            ax, ay = geometry["layout"].chain_anchor(name)
            anchor = (ax - arena.DRAW_OFFSET_X, arena.HEIGHT - ay - arena.DRAW_OFFSET_Y)
            reach = (anchor[0] + (core_x - anchor[0]) * grow, anchor[1] + (core_y - anchor[1]) * grow)
            arena.draw_chain_line(*reach, *anchor, geometry["scale"] * 1.4, alpha)

    def draw_boss_attacks(self):
        for index in range(len(self.slots)):
            with self.focused(index):
                super().draw_boss_attacks()

    def draw_game_end_fade(self):
        pass  # 암전 없음 — 봉인 연출이 끝나면 바로 최종 보스전

    def draw_boss_status(self):
        if not self.ensure_debug_font():
            return
        if self.resealed:
            status = "RESEAL  SEALED"
        else:
            # 게이지 바(x 360~) 왼쪽에 들어가게 짧게: 공격 중인 보스에 > 표시
            labels = []
            for index, slot in enumerate(self.slots):
                boss = slot["boss"]
                pattern = boss.current_pattern.upper() if boss.current_pattern else "-"
                marker = ">" if index == self.attacker else " "
                labels.append(f"{marker}B{slot['boss_id']} {pattern}")
            status = f"RESEAL {' '.join(labels)}"
        self.debug_font.draw(24, arena.HEIGHT - 40, status, (240, 230, 215))

    # --- 다음 ------------------------------------------------------------------
    def finish_battle(self):
        """둘 다 봉인됐다 — 암전 없이 같은 화면에서 최종 보스전이 이어진다."""
        self.battle_finished = True
        if self.scene_manager is None:
            self.quit_requested = True
            return
        next_boss = self.run_state.next_boss_id() if self.run_state else 3
        final = ArenaScene(self.scene_manager, self.run_state, next_boss)
        for name in CARRY_FIELDS:
            setattr(final, name, getattr(self, name))
        final.pressed_keys = set(self.pressed_keys)  # 누르고 있던 이동 키가 그대로 이어진다
        if self.debug_all_skills:
            final.set_debug_all_skills(True)  # 디버그 전체 기술도 이어진다
        final.begin_boss_intro()
        self.scene_manager.change_scene(final)
