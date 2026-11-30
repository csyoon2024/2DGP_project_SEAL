"""보스 사이 추격 구간 — 봉인한 직후, 봉인이 깨지기 전에 다음 방으로 달린다.

전투는 서서 예고를 보고 반응한다. 이 구간은 반대로 "길을 읽고 통과"한다.
  - 조작은 전투와 똑같다: ArenaScene을 상속해 이동·회피·레인 전환 코드를 그대로 쓴다.
    바꿔 끼우는 것은 게이지(없음), 보스(없음 → 뒤쫓는 실루엣), 공격(아무 동작 안 함), 그리기
  - 장애물은 길에 고정돼 있다. 플레이어 위치를 보지 않고 레인과 x를 정해 코스에 미리 깔아 둔다.
    한 무리(1~2개)마다 하나는 레인 중앙을 막아, 가만히 중앙으로 달리면 반드시 부딪힌다
  - 위쪽 방향키(W)는 1.6배로 달린다 — 빨리 끝나지만 장애물을 읽을 시간이 준다.
    아래쪽 방향키(S)는 0.6배 — 읽기 쉽지만 뒤쫓는 보스가 빨리 다가온다
  - 뒤쫓는 보스와의 간격이 자원이다. 1.0배로는 서서히 줄고, 1.6배면 벌어지고, 0.6배면 빨리 준다.
    따라잡히면 체력 1칸을 잃고 간격이 조금 벌어진다. 장애물에 부딪히면 체력 대신 0.3초 멈춰
    간격을 잃는다
  - 시간이 아니라 거리로 끝난다. 출구까지 남은 거리는 화면 상단 막대로 보인다
  - 체력이 0이 되면 이 구간의 처음으로 (보스전으로 돌아가지 않는다).
    끝까지 달리면 결과·기술 선택 화면을 거쳐 다음 보스전
"""

import math
import random

import pico2d

import arena_scene as arena
import boss_sprite
from arena_scene import (
    HEIGHT,
    LANES,
    PLAYER_LOGICAL_WIDTH,
    PLAYER_MAX_HEALTH,
    PLAYER_X_MAX,
    PLAYER_X_MIN,
    WIDTH,
    ArenaScene,
    draw_range_marker,
    lane_point,
    project,
    logical_to_world_x,
)
import sfx
from ui_text import draw_text

# --- 달리기 ------------------------------------------------------------------
# 거리 단위는 1.0배 속도로 1초에 RUN_SPEED만큼. 코스 길이 2000 = 1.0배로 20초 (1.6배 12.5초, 0.6배 33초)
RUN_SPEED = 100.0
CHASE_LENGTH = 2000.0
SPEED_NORMAL = 1.0
SPEED_FAST = 1.6  # 위쪽 방향키 / W
SPEED_SLOW = 0.6  # 아래쪽 방향키 / S
# 위쪽·아래쪽 방향키. Shift는 전투와 같은 회피라 가속에 쓰지 않는다
FAST_KEYS = (pico2d.SDLK_UP, pico2d.SDLK_w)
SLOW_KEYS = (pico2d.SDLK_DOWN, pico2d.SDLK_s)
# 장애물에 부딪히면 이 시간 동안 속도 0 — 대가는 체력이 아니라 간격(거리)이다
OBSTACLE_STUN = 0.3

# --- 뒤쫓는 보스와의 간격 ------------------------------------------------------
# 뒤쫓는 보스는 1.05배로 달린다. 간격 변화 = (내 배율 - 1.05) × RUN_SPEED / 초
#   1.0배 -5/초 (서서히 준다: 20초에 -100), 1.6배 +55/초, 0.6배 -45/초, 멈춤 -105/초 (0.3초에 약 -32)
CHASER_SPEED = 1.05
GAP_START = 150.0
GAP_MAX = 200.0
GAP_CATCH_RECOVER = 80.0  # 따라잡히면 체력 1칸을 잃고 이만큼 다시 벌어진다
GAP_REACH = 50.0  # 이보다 가까우면 보스가 내려찍을 자세를 잡기 시작한다

# --- 장애물 (길에 고정) ---------------------------------------------------------
OBSTACLE_FIRST = 250.0  # 첫 무리의 위치 (코스 거리)
OBSTACLE_SPACING = (300.0, 180.0)  # 무리 사이 거리: 처음 → 코스 75% 지점부터
OBSTACLE_SPACING_RAMP_END = 0.75
OBSTACLE_END_MARGIN = 120.0  # 출구 바로 앞에는 두지 않는다
OBSTACLE_PAIR_CHANCE = 0.45  # 다른 레인에 하나 더 둘 확률
OBSTACLE_WIDE_CHANCE = 0.20  # 한 레인을 거의 막는 넓은 장애물
OBSTACLE_WIDTH = 140  # 논리 폭
OBSTACLE_WIDE_WIDTH = 400
# 첫 장애물은 레인 중앙(x 450)을 반드시 덮는다 — 폭 반 + 플레이어 25 안쪽으로만 흔든다
OBSTACLE_CENTER_JITTER = {OBSTACLE_WIDTH: 60, OBSTACLE_WIDE_WIDTH: 150}
PLAYER_HALF_WIDTH = 25  # resolve_boss_attack과 같은 판정 여유
OPEN_GAP_MIN = 90  # 이만큼의 빈 x 구간이 있어야 그 레인이 "열려 있다"
OBSTACLE_HEIGHT = 120  # 월드 높이
OBSTACLE_START_DEPTH = 0.45  # 뒷벽(0.40) 바로 앞에서 나타난다
OBSTACLE_END_DEPTH = 1.35  # 플레이어를 지나 카메라 쪽으로 빠져나가 사라지는 깊이
# 이 거리 앞부터 보인다 (1.0배 2.4초, 1.6배 1.5초, 0.6배 4초 — 빨리 달릴수록 읽을 시간이 준다)
OBSTACLE_VIEW = 240.0
OBSTACLE_FADE = 40.0  # 나타날 때 서서히 짙어지는 거리

# --- 연출 --------------------------------------------------------------------
CHASE_EXIT_FADE = 0.8  # 출구에 닿은 뒤 문 너머로 하얗게 사라지는 시간
# 바닥 줄·벽 기둥이 흘러가는 빠르기 (깊이 역수 단위 / 거리 RUN_SPEED) — 달린 거리를 따라 흐른다
CHASE_FLOW_SPEED = 1.6
CHASE_FLOW_SPACING = 0.09
CHASE_PILLAR_SPACING = 0.55
CHASE_RED_RGB = (210, 34, 44)  # 뒤에서 번지는 붉은 빛 (깨지는 봉인). 간격이 줄수록 차오른다
# 뒤쫓아 오는 보스 — 화면 아래(카메라 쪽, 플레이어 뒤)에 거대한 반투명 실루엣으로 상체만 보인다.
#   간격이 줄수록 발 위치(pico y)가 FAR → NEAR로 올라온다
CHASER_SCALE = 2.2
CHASER_FOOT_FAR = -470  # 간격 최대: 머리 끝만 겨우
CHASER_FOOT_NEAR = -300  # 간격 0: 가슴까지 올라와 바짝 붙는다
CHASER_RGB = (52, 44, 66)
CHASER_ALPHA = 165
CHASER_BOB = (9.0, 6.5)  # 뛰는 들썩임 (px, rad/초)
CHASER_PARALLAX = 1.25
# 추격 씬 카메라 높이 520 → 430: 레인을 화면 중앙 쪽으로 올려 아래에 뒤쫓는 보스 자리를 만든다.
#   추격 씬의 update·draw 동안만 바꾸고 되돌린다 (보스전은 그대로)
CHASE_CAMERA_HEIGHT = 430


def deadly_range(obstacle):
    """이 장애물에 닿는 플레이어 중심 x 범위."""
    half = obstacle["width"] / 2 + PLAYER_HALF_WIDTH
    return obstacle["x"] - half, obstacle["x"] + half


def lane_is_open(lane, wave):
    """이 무리를 지날 때 그 레인에 플레이어가 설 빈 자리가 OPEN_GAP_MIN 이상 있는가."""
    blocked = sorted(deadly_range(o) for o in wave if o["lane"] == lane)
    cursor = PLAYER_X_MIN
    for low, high in blocked:
        if low - cursor >= OPEN_GAP_MIN:
            return True
        cursor = max(cursor, high)
    return PLAYER_X_MAX - cursor >= OPEN_GAP_MIN


def other_lane(lane):
    return "platform_1" if lane == "platform_2" else "platform_2"


class ChaseScene(ArenaScene):
    def __init__(self, scene_manager=None, run_state=None, record=None,
                 entry_health=PLAYER_MAX_HEALTH):
        super().__init__(scene_manager, run_state, boss_id=1)
        self.record = record
        # 이 구간을 시작할 때의 체력 (전투에서 남은 만큼). 다시 시작하면 이 값으로 돌아간다
        self.entry_health = max(1, min(entry_health, self.stats.max_health))
        self.course_rng = random.Random()
        self.chase_restarts = 0
        self.reset_chase()

    # --- 구간 상태 -----------------------------------------------------------
    def reset_chase(self):
        self.chase_elapsed = 0.0
        self.distance = 0.0
        self.speed_scale = SPEED_NORMAL
        self.stun_timer = 0.0
        self.gap = GAP_START
        self.obstacles = self.build_course()
        self.chase_done = False
        self.exit_elapsed = 0.0
        self.player_health = self.entry_health
        self.player_lane = "platform_2"
        self.player_logical_x = PLAYER_LOGICAL_WIDTH / 2
        self.pressed_keys.clear()
        self.dodge_direction = 0
        self.dodge_elapsed = 0.0
        self.dodge_cooldown = 0.0
        self.invulnerability_timer = 0.0
        self.attack_type = None
        self.lane_transition_target = None
        self.lane_transition_elapsed = 0.0
        self.lane_switch_cooldown = 0.0
        self.momentum = 0

    def progress(self):
        return min(self.distance / CHASE_LENGTH, 1.0)

    # --- 코스 (장애물 배치) ----------------------------------------------------
    def build_course(self):
        """코스 전체의 장애물을 미리 깐다. 플레이어 위치는 보지 않는다."""
        rng = self.course_rng
        obstacles = []
        primary_lanes = []
        at = OBSTACLE_FIRST
        while at <= CHASE_LENGTH - OBSTACLE_END_MARGIN:
            # 중앙을 막는 장애물의 레인은 무작위. 단, 같은 레인이 세 번 연속 나오지 않게 해
            #   어느 레인에서든 가만히 중앙에 있으면 늦어도 세 무리 안에 부딪힌다
            lane = rng.choice(("platform_1", "platform_2"))
            if len(primary_lanes) >= 2 and primary_lanes[-1] == primary_lanes[-2] == lane:
                lane = other_lane(lane)
            primary_lanes.append(lane)
            obstacles.extend(self.make_wave(at, lane))
            ramp = min(at / (CHASE_LENGTH * OBSTACLE_SPACING_RAMP_END), 1.0)
            start, end = OBSTACLE_SPACING
            at += start + (end - start) * ramp
        return obstacles

    def make_wave(self, at, lane):
        rng = self.course_rng
        width = OBSTACLE_WIDE_WIDTH if rng.random() < OBSTACLE_WIDE_CHANCE else OBSTACLE_WIDTH
        jitter = OBSTACLE_CENTER_JITTER[width]
        x = PLAYER_LOGICAL_WIDTH / 2 + rng.uniform(-jitter, jitter)
        wave = [self.new_obstacle(at, lane, x, width)]
        if rng.random() < OBSTACLE_PAIR_CHANCE:
            # 두 번째는 반드시 다른 레인 — 한쪽 길을 막는다. 두 레인이 다 막히면 다시 고른다
            for _ in range(8):
                second = self.new_obstacle(
                    at, other_lane(lane), rng.uniform(OBSTACLE_WIDTH / 2,
                                                      PLAYER_LOGICAL_WIDTH - OBSTACLE_WIDTH / 2),
                    OBSTACLE_WIDTH,
                )
                if any(lane_is_open(name, wave + [second]) for name in LANES):
                    wave.append(second)
                    break
        assert any(lane_is_open(name, wave) for name in LANES), "두 레인이 다 막힌 배치"
        return wave

    @staticmethod
    def new_obstacle(at, lane, x, width):
        x = max(width / 2, min(x, PLAYER_LOGICAL_WIDTH - width / 2))
        return {"at": at, "lane": lane, "x": x, "width": width, "resolved": False}

    # --- 전투에서 바꿔 끼우는 것 ------------------------------------------------
    def start_attack(self, attack_type):
        """공격 버튼은 아무 동작도 하지 않는다 (게이지도 보스도 없다)."""

    def update_gauge(self, fixed_delta):
        """게이지 없음."""

    def debug_skip(self):
        if not self.chase_done:
            self.distance = CHASE_LENGTH

    def update_player_animation(self, moved):
        # 계속 앞으로 달리는 중이므로 좌우로 안 움직여도 달리기 동작을 유지한다.
        # 레인 전환 도약은 전투와 같은 동작
        if self.lane_transition_target is not None:
            super().update_player_animation(moved)
            return
        if self.player_animation != "run":
            self.run_skip_intro = self.player_animation != "idle"
            self.set_player_animation("run")

    def current_speed_scale(self):
        if self.stun_timer > 0:
            return 0.0
        fast = any(key in self.pressed_keys for key in FAST_KEYS)
        slow = any(key in self.pressed_keys for key in SLOW_KEYS)
        if fast and not slow:
            return SPEED_FAST
        if slow and not fast:
            return SPEED_SLOW
        return SPEED_NORMAL

    def update_encounter(self, fixed_delta):
        if self.chase_done:
            self.exit_elapsed += fixed_delta
            if self.exit_elapsed >= CHASE_EXIT_FADE:
                self.finish_chase()
            return

        self.chase_elapsed += fixed_delta
        self.speed_scale = self.current_speed_scale()
        self.stun_timer = max(0.0, self.stun_timer - fixed_delta)
        previous = self.distance
        self.distance += self.speed_scale * RUN_SPEED * fixed_delta
        self.update_obstacles(previous, self.distance)

        # 뒤쫓는 보스와의 간격
        self.gap += (self.speed_scale - CHASER_SPEED) * RUN_SPEED * fixed_delta
        self.gap = min(self.gap, GAP_MAX)
        if self.gap <= 0:
            self.caught_by_chaser()

        if self.player_health <= 0:
            # 이 구간의 처음으로 — 보스전으로는 돌아가지 않는다
            self.chase_restarts += 1
            self.reset_chase()
        elif self.distance >= CHASE_LENGTH:
            self.chase_done = True
            self.obstacles = []

    def caught_by_chaser(self):
        """따라잡혔다 — 내려찍혀 체력 1칸, 간격 일부 회복. 회피 무적으로는 못 피한다."""
        self.gap = GAP_CATCH_RECOVER
        sfx.play("impact")
        self.receive_player_hit(ignore_dodge=True)

    # --- 장애물 ----------------------------------------------------------------
    def update_obstacles(self, previous, current):
        alive = []
        for obstacle in self.obstacles:
            if not obstacle["resolved"] and previous < obstacle["at"] <= current:
                obstacle["resolved"] = True
                self.check_obstacle_hit(obstacle)
            if obstacle["at"] - current > OBSTACLE_VIEW or self.obstacle_depth(obstacle) < OBSTACLE_END_DEPTH:
                alive.append(obstacle)
        self.obstacles = alive

    def check_obstacle_hit(self, obstacle):
        """그 레인, 그 x 범위에 있으면 부딪힌다 (회피 무적은 통한다). 대가는 체력이 아니라 멈춤."""
        if self.debug_invulnerability_enabled or self.invulnerability_timer > 0:
            return False
        low, high = deadly_range(obstacle)
        if self.player_lane != obstacle["lane"] or not low <= self.player_logical_x <= high:
            return False
        self.stun_timer = OBSTACLE_STUN
        self.trigger_impact_flash(*lane_point(self.player_lane, self.player_logical_x))
        self.trigger_screen_shake(*arena.PLAYER_HIT_SHAKE)
        sfx.play("player_hurt")
        return True

    def obstacle_depth(self, obstacle):
        """남은 거리를 깊이 역수(1/s) 공간에 그대로 옮긴다 — 원근상 가까울수록 빨라 보인다.
        멈추면 장애물도 멈추고, 가속하면 빨리 닥쳐온다."""
        u0 = 1.0 / OBSTACLE_START_DEPTH
        u1 = 1.0 / LANES[obstacle["lane"]]["scale"]
        ahead = obstacle["at"] - self.distance
        u = u1 + (u0 - u1) * ahead / OBSTACLE_VIEW
        return 1.0 / max(u, 1e-3)

    def obstacle_visible(self, obstacle):
        return obstacle["at"] - self.distance <= OBSTACLE_VIEW

    def draw_obstacle(self, obstacle):
        lane = LANES[obstacle["lane"]]
        depth = self.obstacle_depth(obstacle)
        elevation = lane["elevation"]
        half = obstacle["width"] / 2
        left = logical_to_world_x(obstacle["x"] - half)
        right = logical_to_world_x(obstacle["x"] + half)
        mid = (left + right) / 2
        # 들쭉날쭉한 돌덩이 (월드 좌표 다각형) — 아랫면은 레인 높이
        outline = [
            (left, 0), (right, 0), (right + 6, OBSTACLE_HEIGHT * 0.55),
            (mid + (right - mid) * 0.5, OBSTACLE_HEIGHT), (mid - (mid - left) * 0.4, OBSTACLE_HEIGHT * 0.92),
            (left - 6, OBSTACLE_HEIGHT * 0.5),
        ]
        points = [project(wx, depth, elevation + wy) for wx, wy in outline]
        fade = min(1.0, (OBSTACLE_VIEW - (obstacle["at"] - self.distance)) / OBSTACLE_FADE)
        top, bottom = (78, 74, 86, round(255 * fade)), (34, 30, 40, round(255 * fade))
        arena.draw_polygon(points, [bottom, bottom, top, top, top, top])
        r, g, b = CHASE_RED_RGB
        arena.set_draw_rgb(r, g, b, round(200 * fade))
        arena.draw_polyline(points)

    def draw_obstacle_warning(self, obstacle):
        """닿을 자리를 레인 위에 표시 — 가까워질수록 빨리 깜빡이다가 마지막엔 켜진 채로."""
        closeness = 1.0 - (obstacle["at"] - self.distance) / OBSTACLE_VIEW
        blink = int(self.chase_elapsed / (0.25 - 0.12 * closeness)) % 2 == 1 or closeness > 0.8
        half = obstacle["width"] / 2
        draw_range_marker(obstacle["lane"], obstacle["x"] - half, obstacle["x"] + half, blink)

    # --- 끝 ------------------------------------------------------------------
    def finish_chase(self):
        if self.battle_finished:
            return
        self.battle_finished = True
        if self.scene_manager is None or self.run_state is None or self.record is None:
            self.quit_requested = True
            return
        from interlude_scene import InterludeScene

        self.scene_manager.change_scene(
            InterludeScene(self.scene_manager, self.run_state, self.record)
        )

    # --- 카메라 높이 (추격 씬 전용) ---------------------------------------------
    def _with_chase_camera(self, fn, *args):
        saved = arena.CAMERA_HEIGHT
        arena.CAMERA_HEIGHT = CHASE_CAMERA_HEIGHT
        try:
            return fn(*args)
        finally:
            arena.CAMERA_HEIGHT = saved

    def update(self, fixed_delta):
        # 충돌 순간의 번쩍임 위치(lane_point) 등도 같은 카메라로 계산되게 update도 감싼다
        self._with_chase_camera(super().update, fixed_delta)

    def draw(self):
        self._with_chase_camera(self._draw_chase)

    # --- 그리기 ----------------------------------------------------------------
    def closeness(self):
        """뒤쫓는 보스가 얼마나 붙었나 (0 = 간격 최대, 1 = 따라잡힘)."""
        return 1.0 - max(0.0, min(self.gap / GAP_MAX, 1.0))

    def _draw_chase(self):
        self.apply_view_zoom()
        if self.screen_shake_timer > 0 and self.screen_shake_duration > 0:
            shake_scale = self.screen_shake_timer / self.screen_shake_duration
            sign = -1 if self.screen_shake_frame % 2 else 1
            arena.DRAW_OFFSET_X = round(self.screen_shake_strength * shake_scale * sign)
            arena.DRAW_OFFSET_Y = round(self.screen_shake_strength * 0.35 * shake_scale * -sign)
        else:
            arena.DRAW_OFFSET_X = arena.DRAW_OFFSET_Y = 0

        flow = self.distance / RUN_SPEED * CHASE_FLOW_SPEED
        arena.draw_void()
        arena.draw_room(with_floor=False)
        self.draw_flowing_pillars(flow)
        arena.draw_back_fog()
        self.draw_exit_door()
        arena.draw_lane("platform_1", "front_lane", "front_edge", 8)
        arena.draw_lane("platform_2", "rear_lane", "rear_edge", 10)
        self.draw_floor_flow(flow)
        self.draw_red_light()
        self.draw_chasing_boss()
        visible = [o for o in self.obstacles if self.obstacle_visible(o)]
        player_depth = LANES[self.player_lane]["scale"]
        for obstacle in visible:
            if not obstacle["resolved"]:
                self.draw_obstacle_warning(obstacle)
        # 플레이어보다 먼 장애물은 플레이어 뒤에, 지나간 것은 앞에 그린다. 먼 것부터
        visible.sort(key=self.obstacle_depth)
        for obstacle in visible:
            if self.obstacle_depth(obstacle) <= player_depth:
                self.draw_obstacle(obstacle)
        self.draw_impact_flash()

        lane = LANES[self.player_lane]
        player_scale = lane["scale"]
        player_elevation = lane["elevation"]
        if self.lane_transition_target is not None:
            target = LANES[self.lane_transition_target]
            progress = min(self.lane_transition_elapsed / self.stats.lane_switch_duration, 1.0)
            player_scale += (target["scale"] - player_scale) * progress
            player_elevation += (target["elevation"] - player_elevation) * progress
        screen_x, player_y = project(
            logical_to_world_x(self.player_logical_x), player_scale, player_elevation
        )
        self.draw_player(screen_x, player_y, player_scale * arena.view_zoom)
        for obstacle in visible:
            if self.obstacle_depth(obstacle) > player_depth:
                self.draw_obstacle(obstacle)
        self.draw_player_health()
        self.draw_skill_list()
        arena.DRAW_OFFSET_X = arena.DRAW_OFFSET_Y = 0
        self.draw_chase_hud()
        if self.chase_done:
            # 문 너머로 — 하얗게 사라진다
            alpha = round(255 * min(self.exit_elapsed / CHASE_EXIT_FADE, 1.0))
            white = (255, 244, 224, alpha)
            arena.draw_polygon(((0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT)), [white] * 4)

    def draw_flowing_pillars(self, flow):
        """벽 기둥이 카메라 쪽으로 지나간다 — 깊이 역수(1/s) 공간에서 같은 간격으로 흘린다."""
        near_u, far_u = 1.0 / 1.05, 1.0 / 0.42
        offset = (flow % CHASE_PILLAR_SPACING)
        depths = []
        u = far_u - offset
        while u > near_u:
            depths.append(1.0 / u)
            u -= CHASE_PILLAR_SPACING
        saved = arena.PILLAR_DEPTHS
        arena.PILLAR_DEPTHS = tuple(sorted(depths))
        try:
            arena.draw_pillars(with_floor=False)
        finally:
            arena.PILLAR_DEPTHS = saved

    def draw_floor_flow(self, flow):
        """레인 윗면을 가로지르는 줄이 앞으로 흘러와 속도감을 준다."""
        for lane_name, rgb in (("platform_1", (255, 150, 100)), ("platform_2", (110, 180, 255))):
            lane = LANES[lane_name]
            near_u, far_u = 1.0 / lane["near"], 1.0 / lane["far"]
            u = far_u - (flow % CHASE_FLOW_SPACING)
            left, right = logical_to_world_x(0), logical_to_world_x(PLAYER_LOGICAL_WIDTH)
            while u > near_u:
                depth = 1.0 / u
                t = (u - near_u) / (far_u - near_u)  # 멀수록 흐리게
                arena.set_draw_rgb(*rgb, round(150 * (1.0 - t)))
                arena.draw_line(
                    *project(left, depth, lane["elevation"]),
                    *project(right, depth, lane["elevation"]),
                )
                u -= CHASE_FLOW_SPACING

    def draw_exit_door(self):
        """앞쪽(소실점) 다음 방의 문 — 달린 거리만큼 커진다."""
        progress = self.progress()
        cx = arena.wall_center_x()
        cy = arena.VANISHING_Y - arena.CAMERA_HEIGHT * arena.BACK_WALL_DEPTH
        half_w = (18 + 70 * progress) * arena.view_zoom
        height = (40 + 170 * progress) * arena.view_zoom
        x0, y0 = arena.zoom_point(cx, cy)
        arena.draw_radial_glow(x0, y0 + height * 0.5, half_w * 3.0, height * 0.9,
                               (255, 236, 200), round(40 + 90 * progress))
        light = (255, 240, 214, 230)
        arena.draw_polygon(
            ((x0 - half_w, y0), (x0 + half_w, y0), (x0 + half_w, y0 + height), (x0 - half_w, y0 + height)),
            [light] * 4,
        )

    def draw_red_light(self):
        """뒤(화면 아래, 카메라 쪽)에서 번지는 붉은 빛 — 뒤쫓는 보스가 가까울수록 차오른다."""
        close = self.closeness()
        pulse = 0.5 + 0.5 * math.sin(self.chase_elapsed * (4.0 + 6.0 * close))
        top = 40 + 250 * close + 14 * pulse
        r, g, b = CHASE_RED_RGB
        bottom = (r, g, b, round(90 + 110 * close))
        clear = (r, g, b, 0)
        arena.draw_polygon(((0, 0), (WIDTH, 0), (WIDTH, top), (0, top)), [bottom, bottom, clear, clear])

    def draw_chasing_boss(self):
        """뒤쫓아 오는 보스 실루엣 — 간격이 줄수록 화면 아래에서 올라온다.
        바짝 붙으면 내려찍기 예고 자세를 잡는다 (따라잡히는 순간 내려찍힌다)."""
        if not boss_sprite.is_available():
            return
        close = self.closeness()
        bob_height, bob_speed = CHASER_BOB
        foot = (
            CHASER_FOOT_FAR
            + (CHASER_FOOT_NEAR - CHASER_FOOT_FAR) * close
            + abs(math.sin(self.chase_elapsed * bob_speed)) * bob_height
        )
        pattern, state, t = None, "rest", 0.0
        if self.gap < GAP_REACH:
            pattern, state = "slam", "telegraph"
            t = 1.0 - max(self.gap, 0.0) / GAP_REACH
        pose = boss_sprite.compute_pose(pattern, state, t, self.chase_elapsed, set())
        center_x = arena.VANISHING_X - arena.camera_x * CHASER_PARALLAX + arena.DRAW_OFFSET_X
        foot_screen = (center_x, HEIGHT - (foot + arena.DRAW_OFFSET_Y))
        layout = boss_sprite.Layout(pose, foot_screen, CHASER_SCALE, 0.0)
        for name in ("body", "arm_l", "arm_r"):
            layout.draw(name, color=CHASER_RGB, alpha=CHASER_ALPHA)
        # 붉은 핵 — 그림자 속에서 유일하게 또렷한 빛
        core_x, core_y = layout.core()
        core = (core_x - arena.DRAW_OFFSET_X, HEIGHT - core_y - arena.DRAW_OFFSET_Y)
        pulse = 0.5 + 0.5 * math.sin(self.chase_elapsed * 5.0)
        arena.draw_radial_glow(*core, 90 + 30 * pulse, 70 + 24 * pulse, (255, 60, 60), round(150 + 60 * pulse))
        arena.set_draw_rgb(255, 200, 190, 255)
        arena.draw_filled_circle(*core, 7)

    def draw_chase_hud(self):
        """상단: 출구까지 남은 거리 막대. 하단: 뒤쫓는 보스와의 간격 막대. 속도, 다시 시작한 횟수."""
        progress = self.progress()
        left, right, bottom, top = 360, 920, 656, 672
        arena.set_draw_rgb(10, 12, 16, 220)
        arena.draw_filled_rectangle(left, bottom, right, top)
        arena.set_draw_rgb(255, 236, 200, 255)
        arena.draw_filled_rectangle(left, bottom, left + (right - left) * progress, top)
        arena.set_draw_rgb(120, 126, 140, 255)
        arena.draw_rectangle(left, bottom, right, top)
        draw_text(WIDTH / 2, 692, "봉인이 깨지기 전에 다음 방으로", 18, (240, 230, 215), align="center")
        remaining = max(0.0, CHASE_LENGTH - self.distance)
        draw_text(right + 12, 664, f"출구 {remaining / 10:4.0f}m", 16, (240, 230, 215))
        if self.chase_restarts:
            draw_text(left, 636, f"다시 시작 {self.chase_restarts}회", 15, (200, 120, 120))

        # 뒤쫓는 보스와의 간격 — 줄어들수록 붉게
        close = self.closeness()
        g_left, g_right, g_bottom, g_top = WIDTH / 2 - 140, WIDTH / 2 + 140, 22, 32
        arena.set_draw_rgb(10, 12, 16, 200)
        arena.draw_filled_rectangle(g_left, g_bottom, g_right, g_top)
        arena.set_draw_rgb(round(120 + 135 * close), round(200 - 170 * close), round(200 - 160 * close), 255)
        arena.draw_filled_rectangle(g_left, g_bottom, g_left + (g_right - g_left) * (1.0 - close), g_top)
        arena.set_draw_rgb(120, 126, 140, 255)
        arena.draw_rectangle(g_left, g_bottom, g_right, g_top)
        draw_text(g_left - 10, 27, "뒤", 15, (240, 200, 200), align="right")
        if self.stun_timer > 0:
            label, color = "부딪힘!", (255, 120, 110)
        elif self.speed_scale > SPEED_NORMAL:
            label, color = "가속", (255, 236, 200)
        elif self.speed_scale < SPEED_NORMAL:
            label, color = "감속", (170, 200, 255)
        else:
            label, color = "", None
        if label:
            draw_text(g_right + 12, 27, label, 15, color)
