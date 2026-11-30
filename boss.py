from dataclasses import dataclass


PHASE_PATTERNS = {
    # 후려치기(backhand) 추가로 가중치 재배분 — 1페이즈 slam 50 → 40, shockwave 30 → 25,
    # charge 20 → 15 / 2페이즈 slam 35 → 30, charge 20 → 15, homing 15 → 10
    1: {
        "slam": 40,
        "backhand": 20,
        "shockwave": 25,
        "charge": 15,
    },
    2: {
        "slam": 30,
        "backhand": 15,
        "shockwave": 20,
        "charge": 15,
        "homing": 10,
        "slam_double": 10,
    },
}
BOSS_HOME_X = 450

# 페이즈별 수치 차등 — 페이즈로 달라지는 수치는 전부 여기 모은다 (패턴 가중치는 PHASE_PATTERNS).
# 누수 속도(SealGauge.LEAK_PER_SECOND)는 일부러 넣지 않았다: 올리면 순수지가 떨어져
# 페이즈가 길어지고, 2페이즈는 이미 약 40초로 상한이다.
PHASE_MODIFIERS = {
    1: {
        # 예고 1.00 → 1.15: 시전이 너무 빠르다는 플레이 피드백. 내리찍기 0.35 → 0.40,
        #   돌진 0.70 → 0.805, 충격파 1.00 → 1.15. 지속·후경직은 그대로라 패턴 주기만
        #   평균 약 0.09초(≈5%) 길어진다
        "telegraph_scale": 1.15,
        "hit_loss": 0.15,
        "awaken_threshold": 0.85,
    },
    2: {
        # 예고 0.85 → 1.00: 시전이 너무 빠르다는 플레이 피드백으로 1페이즈와 함께 늦췄다.
        #   1페이즈(1.15)보다 15%쯤 빠른 차등은 유지된다. 내리찍기 0.35, 돌진 0.70,
        #   충격파 1.00, 유도탄 0.80 = 차등 도입 전 원래 값이라 전투 길이(약 40초)도 원래대로다
        "telegraph_scale": 1.00,
        # 피격 손실 0.15 → 0.18 (+20%): 2페이즈의 실수 대가를 키운다. 각성 중 손실도 같은 비율
        #   (0.20 → 0.24). 안 맞으면 전투 길이에 영향이 없다
        "hit_loss": 0.18,
        # 각성 진입 0.85 → 0.80: 더 일찍 각성한다. 해제선 0.60과 0.20 간격이 남아 경계에서
        #   깜빡이지 않는다
        "awaken_threshold": 0.80,
    },
}
# 예고 시간 하한(초). 사람 반응 한계가 0.25초 근처라 그 아래로 내려가면 실력이 아니라 운이 된다
MIN_TELEGRAPH = 0.30


def telegraph_duration(pattern, phase, extra_scale=1.0):
    """페이즈 배율(× 보스 2 팔 분노 배율)과 하한을 적용한 예고 시간. 패턴 시작 시 한 번만 계산."""
    scale = PHASE_MODIFIERS[phase]["telegraph_scale"]
    if extra_scale != 1.0:
        scale *= extra_scale
    return max(MIN_TELEGRAPH, PATTERNS[pattern]["telegraph"] * scale)
# ---------------------------------------------------------------------------
# 부위 파괴. 공격이 적중한 순간 플레이어의 논리 x가 어느 구역인지로 맞은 부위를 정한다.
# 공격 가능 범위는 부위 구역 전체 300~600 ± 30 = 270~630 (arena_scene.ATTACK_EDGE_MARGIN,
# 바라보는 방향과 무관). 이름은 화면 기준 (보스 기준 좌우는 헷갈린다). 구역은 겹치지 않고,
# 270~300 / 600~630처럼 구역 밖 끝자락은 가까운 팔로 친다 (part_at).
#
# 구역 경계는 숫자로 적지 않는다. 가운데(핵) 구역의 반폭 = 몸통이 화면에 그려지는 반폭을 논리 x로
#   바꾼 값 + CORE_ZONE_MARGIN이고, 팔 구역은 그 바깥부터 ZONE_OUTER_HALF까지다. 몸통 반폭은
#   그리기 쪽(arena_scene)만 알므로 arena_scene이 불러올 때 set_core_body_half_width로 넣는다.
#   예전 400~500(반폭 50)은 몸통(반폭 ≈ 96)보다 좁아 몸통 가장자리를 때리면 팔이 맞았다.
# 부위 표는 (이름, 구역, 내구도 — None이면 파괴 불가). 구역 = "left" / "center" / "right"
# 내구도 8: 기본 공격(1) 8회 또는 강공격(3) 3회. 그동안 게이지를 못 미는 대가로 적당한 길이
# ---------------------------------------------------------------------------
ZONE_CENTER = BOSS_HOME_X  # 구역 표의 기준 x (단독 전투의 보스 자리). 다른 자리의 보스는 part_at에서 옮겨 본다
ZONE_OUTER_HALF = 150  # 팔 구역 바깥 끝 = 가운데 ± 150 (300~600 — 공격은 여기서 ±30 더 닿는다)
CORE_ZONE_MARGIN = 6  # 몸통 끝에서 이만큼 더 핵 — 몸통 가장자리를 정확히 때려도 핵이 맞게
# 조준 히스테리시스: 한번 노린 부위는 경계를 이만큼(논리 x) 넘어서야 다른 부위로 바뀐다.
#   조준 표시와 실제 판정이 같은 값을 쓴다 (경계에서 표시가 깜빡이지 않게)
AIM_HYSTERESIS = 15
_core_zone_half = 50.0 + CORE_ZONE_MARGIN  # set_core_body_half_width 전의 기본값 (예전 구역)


def set_core_body_half_width(body_half_logical):
    """몸통 반폭(논리 x)으로 핵 구역 반폭을 정한다. 팔 구역이 최소 1은 남게 묶는다."""
    global _core_zone_half
    _core_zone_half = min(body_half_logical + CORE_ZONE_MARGIN, ZONE_OUTER_HALF - 1)


def core_zone_half():
    return _core_zone_half


def zone_bounds(zone):
    """구역 이름 → (왼쪽 x, 오른쪽 x) (가운데 450 기준)."""
    half = _core_zone_half
    return {
        "left": (ZONE_CENTER - ZONE_OUTER_HALF, ZONE_CENTER - half),
        "center": (ZONE_CENTER - half, ZONE_CENTER + half),
        "right": (ZONE_CENTER + half, ZONE_CENTER + ZONE_OUTER_HALF),
    }[zone]


def zone_parts(table):
    """부위 표(이름, 구역, 내구도) → (이름, 왼쪽 x, 오른쪽 x, 내구도). 지금 핵 반폭으로 계산한다."""
    return tuple((name, *zone_bounds(zone), durability) for name, zone, durability in table)


BOSS_PARTS = (
    ("arm_l", "left", 8),  # 화면 왼쪽 팔
    ("core", "center", None),  # 핵 — 게이지를 미는 곳
    ("arm_r", "right", 8),  # 화면 오른쪽 팔
)
# 팔에 맞았을 때 깎이는 내구도. 팔에 맞으면 게이지는 밀지 않는다
PART_DAMAGE = {"basic": 1, "heavy": 3}
# 팔을 부순 순간의 일회성 보상: 게이지를 플레이어 쪽으로 이만큼 민다 (기본 4 / 강공격 12와 같은 척도.
#   SealGauge.GAUGE_CHANGE_SCALE이 똑같이 곱해진다)
PART_BREAK_GAUGE_BONUS = 0.10
# 패턴을 쓰는 부위. 팔이 부서지면 그 팔을 쓰는 패턴은 그 전투 동안 나오지 않는다.
#   both_arms: 하나라도 부서지면 사용 불가. body·core: 파괴 불가라 항상 남는다
PATTERN_PART = {
    "slam": "arm_r",
    "backhand": "arm_l",
    "shockwave": "both_arms",
    "slam_double": "both_arms",
    "charge": "body",
    "homing": "core",
}


def part_at(logical_x, parts=None, is_broken=lambda name: False):
    """논리 x가 속한 부위 이름. 구역 밖 끝자락은 가장 가까운 구역으로.

    parts: zone_parts로 계산한 (이름, 왼쪽, 오른쪽, 내구도) 목록. None이면 보스 1 표.

    같은 구역에 부위가 여럿이면(보스 2: 장갑 위에 핵) 앞에 적힌 것이 먼저 맞고,
    그것이 부서졌을 때만 다음 것이 드러난다. 한 구역에 부위가 하나뿐이면 부서졌어도
    그 부위다 (부서진 팔 구역은 핵이 되지 않는다).
    """
    if parts is None:
        parts = zone_parts(BOSS_PARTS)
    first_left, last_right = min(p[1] for p in parts), max(p[2] for p in parts)
    x = min(max(logical_x, first_left), last_right - 1e-6)
    candidates = [name for name, left, right, _ in parts if left <= x < right]
    for name in candidates[:-1]:
        if not is_broken(name):
            return name
    return candidates[-1]


def part_at_sticky(logical_x, current, parts=None, is_broken=lambda name: False, margin=AIM_HYSTERESIS):
    """히스테리시스가 있는 part_at. 지금 노리는 부위(current)는 경계를 margin 넘어서야 바뀐다.

    current가 더는 맞을 수 없는 부위면(보스 2 장갑이 깨져 그 자리가 핵이 됨) 바로 바뀐다 —
    ±margin 어디에서도 current가 나오지 않기 때문이다.
    """
    raw = part_at(logical_x, parts, is_broken)
    if current is None or raw == current:
        return raw
    if part_at(logical_x - margin, parts, is_broken) == current or part_at(logical_x + margin, parts, is_broken) == current:
        return current
    return raw


# ---------------------------------------------------------------------------
# 보스 2 — 핵이 장갑에 덮여 있어 순서가 강제된다 (보스 1은 핵을 바로 칠 수 있다).
# 장갑이 멀쩡한 동안 가운데 구역을 때리면 장갑이 맞고, 부서지면 그 자리가 핵이 된다.
#   내구도 20: 강공격 7회 / 기본 20회. 팔을 하나 부술 때마다 8씩 깎여(ARMOR_DAMAGE_PER_ARM)
#   팔부터 부수면 장갑이 빨리 열린다 — 직접 두들기는 길과 팔을 도는 길 두 가지
# ---------------------------------------------------------------------------
BOSS2_PARTS = (
    ("arm_l", "left", 8),
    ("armor", "center", 20),  # 핵을 덮고 있다 — 같은 구역의 core보다 먼저 맞는다
    ("arm_r", "right", 8),
    ("core", "center", None),  # 장갑이 부서진 뒤에만 노출
)
ARMOR_DAMAGE_PER_ARM = 8
# 장갑이 부서지는 순간의 보상: 게이지를 이만큼 민다 (팔 파괴 10보다 큰 일회성 보상.
#   SealGauge.GAUGE_CHANGE_SCALE이 곱해진다)
ARMOR_BREAK_GAUGE_BONUS = 0.20
# 장갑 단계 누수 배율. 이 단계엔 어떤 타격도 게이지를 밀지 못해서, 누수가 그대로면
#   되밀 방법 없이 계속 밀려 금방 각성한다 → 절반으로
ARMOR_STAGE_LEAK_SCALE = 0.5
# 보스 2의 페이즈 = 장갑(1) / 핵(2). 광역(충격파)과 관통(돌진) 비중을 높여 뒷줄에 머물기가
#   보스 1보다 어렵다
BOSS2_PHASE_PATTERNS = {
    1: {"shockwave": 35, "charge": 30, "slam": 20, "backhand": 15},
    2: {
        "shockwave": 25,
        "charge": 25,
        "slam": 20,
        "backhand": 10,
        "homing": 10,
        "slam_double": 10,
    },
}
# 보스 2 전용: 부서진 팔 수에 따라 남은 패턴의 예고 시간에 곱한다 (하한 MIN_TELEGRAPH 유지).
#   부위 파괴가 공짜가 아니게 되고, 보스가 팔을 잃고 사나워지는 것처럼 보인다
BOSS2_ARM_RAGE = (1.00, 0.85, 0.75)  # 부서진 팔 0 / 1 / 2개

# ---------------------------------------------------------------------------
# 보스 3 (최종) — 부순 팔이 되살아난다. 부위 파괴가 영구 제거가 아니라 핵을 칠 시간을 버는 창이 된다.
# 핵은 항상 노출 (보스 2와 다름). 승리 조건은 보스 1과 같다 — 핵을 쳐서 게이지를 끝까지 민다.
#   팔 내구도 10: 보스 1·2(8)보다 조금 단단하다 — 부숴도 되살아나므로 한 번 부수는 값이 너무 싸지 않게
# ---------------------------------------------------------------------------
BOSS3_PARTS = (
    ("arm_l", "left", 10),
    ("core", "center", None),
    ("arm_r", "right", 10),
)
# 보스 1·2의 패턴을 전부 쓴다 (새 패턴 없음). 1페이즈부터 유도탄이 나온다
BOSS3_PHASE_PATTERNS = {
    1: {"slam": 25, "backhand": 20, "shockwave": 20, "charge": 20, "homing": 15},
    2: {"slam": 20, "backhand": 15, "shockwave": 20, "charge": 15, "homing": 15, "slam_double": 15},
}
# 보스 3 전용: 페이즈별로 예고 시간에 더 곱하는 배율 (PHASE_MODIFIERS 위에 곱한다, 하한 0.30초 유지).
#   2페이즈 0.85: 최종 보스의 2페이즈는 보스 1·2의 2페이즈보다 한 단계 빠르다
BOSS3_TELEGRAPH_EXTRA = {1: 1.00, 2: 0.85}
# 보스 3 팔 재생 시간(초, 실제 시간 — 테스트용 보스 속도 배율과 무관). 부서진 뒤 이만큼 지나면
#   내구도가 가득 찬 채로 돌아온다. 지금 페이즈 값으로 판정하므로 1페이즈에 부서진 팔도
#   2페이즈에 들어서면 9초 기준으로 빨라진다. 양팔은 각자의 시계로 따로 돈다.
#   1페이즈 15초: 한쪽 팔을 부순 뒤 핵을 여러 번 칠 수 있는 창
#   2페이즈 9초: 창이 눈에 띄게 짧아져 부수고 바로 핵으로 돌아가야 한다
REGEN_SECONDS = {1: 15.0, 2: 9.0}
# 재생 예고: 남은 시간이 이 아래면 그 팔이 붉게 맥동한다 (대비할 수 있게)
REGEN_WARNING_SECONDS = 3.0

BOSS_DEFS = {
    1: {"parts": BOSS_PARTS, "phase_patterns": PHASE_PATTERNS, "arm_rage": None},
    2: {"parts": BOSS2_PARTS, "phase_patterns": BOSS2_PHASE_PATTERNS, "arm_rage": BOSS2_ARM_RAGE},
    3: {
        "parts": BOSS3_PARTS,
        "phase_patterns": BOSS3_PHASE_PATTERNS,
        "arm_rage": None,
        "telegraph_extra": BOSS3_TELEGRAPH_EXTRA,
        "regen": REGEN_SECONDS,
    },
}


# 내리찍기 충격이 앞줄에 먼저 닿고 뒷줄에는 이만큼 늦게 닿는다 (초).
#   보스에서 가까운 앞줄이 먼저 맞아야 내리찍은 충격이 앞으로 퍼져 나오는 것처럼 읽힌다.
#   0.12: 두 번 터지는 게 눈에 보일 만큼 길고, 내리찍기 실행 시간(0.15)과
#   연속 내리찍기 2타(0.30 + 0.12 = 0.42 < 0.45) 안에 들어갈 만큼 짧다
SLAM_REAR_DELAY = 0.12

PATTERNS = {
    "slam": {
        "kind": "front",
        "telegraph": 0.35,
        "duration": 0.15,
        "recovery": 0.40,
        "hitbox_width": 80,
        "hit_times": (0.0,),
        "telegraph_blink": (0.20, 0.15),
        "aim": "player_x",
        "marker": "spot",
        "pose": "slam",
        "shake": (6, 0.12),
    },
    # 후려치기 — 왼팔(arm_l)을 수평으로 뻗어 옆에서 쓸어친다. 앞줄 전용. 뒷줄로 물러나야만 피한다.
    #   판정폭 200 → 440: 200은 플레이어 반폭(25)을 더해도 좌우 125까지만 닿아 회피 대시(160)나
    #   예고 중 걷기(0.575초 × 320 ≈ 184)로 빠져나갈 수 있었다. 예고 시작과 동시에 회피 + 이어 걷기가
    #   가장 멀리 가는 방법이고 1페이즈에서 235를 간다 (측정). 440이면 도달 245로 이것도 넘는다.
    #   회피 무적도 이 패턴에는 적용되지 않는다 (ArenaScene.resolve_boss_attack)
    "backhand": {
        "kind": "front",
        "telegraph": 0.50,
        "duration": 0.20,
        "recovery": 0.60,
        "hitbox_width": 440,
        "hit_times": (0.0,),
        "telegraph_blink": (0.25, 0.15, 0.10),
        "aim": "player_x",
        "marker": "sweep",
        "pose": "backhand",
        "shake": (8, 0.14),
    },
    "charge": {
        "kind": "pierce",
        "telegraph": 0.70,
        "duration": 0.40,
        "recovery": 1.00,
        "hitbox_width": 60,
        "hit_times": (0.0,),
        "telegraph_blink": (0.25, 0.20, 0.15, 0.10),
        "aim": "player_x",
        "marker": "column",
        "pose": "charge",
        "shake": (12, 0.25),
    },
    "shockwave": {
        "kind": "wide",
        "telegraph": 1.00,
        "duration": 0.20,
        "recovery": 0.50,
        "hitbox_width": None,
        "hit_times": (0.0,),
        "telegraph_blink": (0.30, 0.25, 0.20, 0.15, 0.10),
        "aim": "player_lane",
        "marker": "lane",
        "pose": "shockwave",
        "shake": (10, 0.20),
    },
    "homing": {
        "kind": "homing",
        "telegraph": 0.80,
        "duration": 0.30,
        "recovery": 0.40,
        "hitbox_width": 50,
        "hit_times": (0.30,),
        "telegraph_blink": (0.30, 0.20, 0.15, 0.15),
        "aim": "track",
        "marker": "spot",
        "pose": "homing",
        "shake": (6, 0.10),
    },
    "slam_double": {
        "kind": "front",
        "telegraph": 0.35,
        "duration": 0.45,
        "recovery": 0.50,
        "hitbox_width": 80,
        "hit_times": (0.0, 0.30),
        "telegraph_blink": (0.20, 0.15),
        "aim": "player_x",
        "marker": "two_spots",
        "pose": "slam_double",
        "shake": (8, 0.12),
    },
}


@dataclass(frozen=True)
class BossAttack:
    pattern: str
    kind: str
    target_lane: str | None
    target_x: float | None
    hitbox_width: float | None
    hit_index: int = 0
    # 내리찍기의 뒷줄 시간차 타격이면 True
    delayed: bool = False


class BossController:
    PATTERN_GAP = 0.60
    AWAKENING_DEMO_DURATION = 2.0
    AWAKENING_SIZE_SCALE = 1.4
    AWAKENING_HITBOX_SCALE = 1.4

    def __init__(self, boss_id=1, home_x=BOSS_HOME_X):
        self.boss_id = boss_id
        # 보스가 결박된 자리(논리 x). 단독 전투는 가운데 450, 재봉인 구간은 보스 1 250 / 보스 2 650.
        #   부위 구역(가운데 ± 150)과 돌진 조준이 모두 이 자리를 기준으로 옮겨 간다
        self.home_x = home_x
        definition = BOSS_DEFS[boss_id]
        self.part_table = definition["parts"]
        self.phase_patterns = definition["phase_patterns"]
        self.arm_rage = definition["arm_rage"]
        # 페이즈별 추가 예고 배율 (보스 3 2페이즈 0.85). 없으면 1
        self.telegraph_extra = definition.get("telegraph_extra", {})
        # 팔 재생 시간 (보스 3만). None이면 부서진 팔은 영구히 부서진 채
        self.regen_seconds = definition.get("regen")
        self.awakened = False
        self.phase = 1
        self.reset_parts()
        self.reset_for_phase(1)

    # --- 부위 -----------------------------------------------------------------
    def reset_parts(self):
        """부위 내구도는 한 전투 내내 이어진다 (페이즈 전환·사망 재시작에서도 유지)."""
        self.part_durability = {
            name: durability
            for name, _, _, durability in self.parts
            if durability is not None
        }
        # 보스 3: 부서진 팔마다 부서진 뒤 지난 시간 (팔별로 독립)
        self.regen_elapsed = {}

    # --- 재생 (보스 3) --------------------------------------------------------
    def tick_regen(self, delta, phase):
        """부서진 팔의 재생 시계를 돌린다. 이번에 되살아난 팔 이름 목록."""
        if not self.regen_seconds:
            return []
        revived = []
        for name in list(self.regen_elapsed):
            self.regen_elapsed[name] += delta
            if self.regen_elapsed[name] >= self.regen_seconds[phase]:
                del self.regen_elapsed[name]
                self.part_durability[name] = self.part_total(name)
                revived.append(name)
        return revived

    def regen_remaining(self, name, phase):
        """재생까지 남은 초. 재생 대상이 아니면 None."""
        if not self.regen_seconds or name not in self.regen_elapsed:
            return None
        return max(0.0, self.regen_seconds[phase] - self.regen_elapsed[name])

    def part_total(self, name):
        return dict((n, d) for n, _, _, d in self.parts)[name]

    def broken_part_names(self):
        """지금 부서져 있는 부위 이름 (정의 순서)."""
        return [name for name, _, _, durability in self.parts if durability is not None and self.part_broken(name)]

    def restore_broken_parts(self, names):
        """이전 전투에서 부서진 부위를 부서진 상태로 되돌린다 (보상·연출·연쇄 없이 상태만)."""
        for name in names:
            if name in self.part_durability:
                self.part_durability[name] = 0

    def part_broken(self, name):
        return name in self.part_durability and self.part_durability[name] <= 0

    def pattern_available(self, pattern):
        part = PATTERN_PART.get(pattern)
        if part == "both_arms":
            return not (self.part_broken("arm_l") or self.part_broken("arm_r"))
        if part in self.part_durability:
            return not self.part_broken(part)
        return True

    @property
    def parts(self):
        """(이름, 왼쪽 x, 오른쪽 x, 내구도) — 핵 반폭(몸통 폭)으로 그때그때 계산한다 (가운데 450 기준)."""
        return zone_parts(self.part_table)

    def part_at(self, logical_x, current=None):
        """이 보스에서 논리 x에 맞을 부위 (보스 2는 장갑이 부서지기 전까지 가운데가 장갑).

        current: 지금 노리고 있는 부위 — 주면 경계에 히스테리시스(AIM_HYSTERESIS)가 걸린다.
        """
        # 부위 구역은 가운데(450) 기준으로 적혀 있다 — 보스가 있는 자리만큼 옮겨서 본다
        x = logical_x - self.zone_shift()
        return part_at_sticky(x, current, self.parts, self.part_broken)

    def zone_shift(self):
        """부위 구역(가운데 450 기준)을 지금 보스 자리로 옮기는 양. 보스가 움직이면 구역도 따라간다.

        예전에는 결박된 자리(home_x) 기준이었다. 평소엔 position_x == home_x라 같고, 다른 건
        최종 보스 흡수 연출(조작 불가)뿐이다. 공격 사거리(arena_scene.attack_reaches_boss)도 같은 값을 쓴다.
        """
        return self.position_x - BOSS_HOME_X

    def zone_edges(self):
        """구역 경계 x 네 개 (이 보스 자리 기준) — 디버그 표시용."""
        shift = self.zone_shift()
        half = core_zone_half()
        return tuple(ZONE_CENTER + shift + d for d in (-ZONE_OUTER_HALF, -half, half, ZONE_OUTER_HALF))

    def has_armor(self):
        return "armor" in self.part_durability

    def armor_intact(self):
        return self.has_armor() and not self.part_broken("armor")

    def broken_arm_count(self):
        return sum(1 for name in ("arm_l", "arm_r") if self.part_broken(name))

    def rage_scale(self):
        """보스 2: 부서진 팔 수에 따른 예고 배율. 보스 1은 항상 1."""
        if self.arm_rage is None:
            return 1.0
        return self.arm_rage[self.broken_arm_count()]

    def damage_part(self, name, amount):
        """부위 내구도를 깎는다. 이번에 부서진 부위 이름 목록을 돌려준다 (없으면 빈 목록).

        보스 2: 팔이 부서지면 장갑도 ARMOR_DAMAGE_PER_ARM만큼 깎인다 (그걸로 장갑이 부서질 수도 있다).
        """
        if name not in self.part_durability or self.part_broken(name):
            return []
        self.part_durability[name] = max(0, self.part_durability[name] - amount)
        if self.part_durability[name] > 0:
            return []
        broken = [name]
        if self.regen_seconds and name in ("arm_l", "arm_r"):
            self.regen_elapsed[name] = 0.0
        if name in ("arm_l", "arm_r") and self.armor_intact():
            broken += self.damage_part("armor", ARMOR_DAMAGE_PER_ARM)
        self._cancel_unavailable_pattern()
        return broken

    def break_part(self, name):
        """디버그: 즉시 파괴. 이번에 부서진 부위 목록."""
        if name not in self.part_durability or self.part_broken(name):
            return []
        return self.damage_part(name, self.part_durability[name])

    def _cancel_unavailable_pattern(self):
        # 부서진 팔은 이후 어떤 패턴에도 쓰이지 않는다 — 예고·실행 중이던 패턴이면 취소한다
        if self.current_pattern is None or self.pattern_available(self.current_pattern):
            return
        self.state = "rest"
        self.timer = self.PATTERN_GAP
        self.previous_pattern = self.current_pattern
        self.current_pattern = None
        self.target_lane = None
        self.target_x = None
        self.pending_rear_hits = []

    def reset_for_phase(self, phase):
        self.state = "rest"
        self.timer = self.PATTERN_GAP
        self.phase = phase
        self.current_pattern = None
        self.previous_pattern = None
        self.target_lane = None
        self.target_x = None
        self.attack_elapsed = 0.0
        self.next_hit_index = 0
        self.telegraph_elapsed = 0.0
        # 이번 패턴의 예고 시간 (페이즈 배율 적용, 패턴 시작 시 고정)
        self.current_telegraph = 0.0
        self.secondary_target_x = None
        # 아직 터지지 않은 뒷줄 시간차 타격: (공격 경과 시간, BossAttack)
        self.pending_rear_hits = []
        self.forward_progress = 0.0
        # 보스는 대좌에 결박돼 옆으로 움직이지 않는다. 판정·매몰선 x는 항상 중앙
        self.position_x = self.home_x
        # 돌진 조준 오프셋(논리 x). 예고 시작 시 플레이어 쪽으로 정하고, 상체만 그쪽으로 기운다
        self.charge_lean_x = 0.0
        # 기울기 진행도 0~1: 예고 동안 0 → 1, 돌진·후경직 동안 1, 다음 공백 동안 1 → 0
        self.lean_progress = 0.0

    def begin_awakening_demo(self):
        self.awakened = True
        self.state = "awakening"
        self.timer = self.AWAKENING_DEMO_DURATION

    def set_awakened(self, awakened):
        if self.state != "awakening":
            self.awakened = awakened

    def update(self, fixed_delta, phase, player_lane, player_x, rng, forced_pattern=None):
        self.phase = phase
        attacks = []

        if self.state == "awakening":
            self.timer -= fixed_delta
            if self.timer <= 1e-9:
                # 2페이즈 진입 연출이 끝나도 각성을 풀지 않는다 (2페이즈는 계속 각성)
                self.state = "rest"
                self.timer = self.PATTERN_GAP
            return attacks

        if self.state == "rest":
            self.timer -= fixed_delta
            if self.previous_pattern == "charge":
                self.forward_progress = max(
                    0.0,
                    self.forward_progress - fixed_delta / self.PATTERN_GAP,
                )
                # 후경직이 끝나면 공백 시간 동안 상체를 다시 세운다
                self.lean_progress = max(
                    0.0,
                    self.lean_progress - fixed_delta / self.PATTERN_GAP,
                )
            if self.timer <= 1e-9:
                self._begin_pattern(phase, player_lane, player_x, rng, forced_pattern)
            return attacks

        if self.state == "telegraph":
            self.timer -= fixed_delta
            self.telegraph_elapsed += fixed_delta
            if self.current_pattern == "charge":
                # 예고 동안 플레이어 쪽으로 서서히 기운다
                self.lean_progress = min(
                    self.telegraph_elapsed / self.current_telegraph,
                    1.0,
                )
            if self.timer <= 1e-9:
                self.state = "active"
                self.timer = PATTERNS[self.current_pattern]["duration"]
                self.attack_elapsed = 0.0
                self.next_hit_index = 0
                attacks.extend(self._collect_attacks(0.0))
            return attacks

        if self.state == "active":
            self.timer -= fixed_delta
            self.attack_elapsed += fixed_delta
            if self.current_pattern == "homing":
                self.target_lane = player_lane
                self.target_x = player_x
            elif self.current_pattern == "charge":
                duration = PATTERNS["charge"]["duration"]
                self.forward_progress = min(self.attack_elapsed / duration, 1.0)
                self.lean_progress = 1.0
            attacks.extend(self._collect_attacks(self.attack_elapsed))
            if self.timer <= 1e-9:
                # 실행이 끝나기 전에 못 터진 뒷줄 타격이 있으면 여기서 마저 터뜨린다
                attacks.extend(attack for _, attack in self.pending_rear_hits)
                self.pending_rear_hits = []
                self.state = "recovery"
                self.timer = PATTERNS[self.current_pattern]["recovery"]
                if self.current_pattern == "charge":
                    self.forward_progress = 1.0
            return attacks

        self.timer -= fixed_delta
        if self.timer <= 1e-9:
            self.state = "rest"
            self.timer = self.PATTERN_GAP
            self.previous_pattern = self.current_pattern
            self.current_pattern = None
            self.target_lane = None
            self.target_x = None
        return attacks

    def _begin_pattern(self, phase, player_lane, player_x, rng, forced_pattern):
        # 부서진 팔이 쓰던 패턴은 뺀다. 남은 가중치는 상대 비율 그대로 다시 나뉜다
        #   (rng.choices는 가중치 합으로 나눠 뽑으므로 재정규화가 자동이다)
        weights = {
            name: weight
            for name, weight in self.phase_patterns[phase].items()
            if self.pattern_available(name)
        }
        if forced_pattern in weights:
            pattern = forced_pattern
        else:
            candidates = [
                name
                for name in weights
                if name != self.previous_pattern and weights[name] > 0
            ]
            if not candidates:
                candidates = list(weights)
            pattern = rng.choices(
                candidates,
                weights=[weights[name] for name in candidates],
                k=1,
            )[0]

        self.current_pattern = pattern
        self.target_x = None
        self.secondary_target_x = None
        self.pending_rear_hits = []
        if pattern in ("slam", "slam_double", "backhand"):
            # 조준은 예고 시작 시 플레이어 논리 x로 고정
            self.target_x = player_x
            self.target_lane = "platform_1"
        elif pattern == "charge":
            # 조준은 예고 시작에 고정. 판정 x는 기울기 오프셋 기준으로 계산한다
            self.charge_lean_x = player_x - self.home_x
            self.lean_progress = 0.0
            self.target_x = self.home_x + self.charge_lean_x
            self.target_lane = None
        elif pattern == "shockwave":
            self.target_lane = player_lane
        elif pattern == "homing":
            self.target_lane = player_lane
            self.target_x = player_x
        else:
            self.target_lane = None
        if pattern == "slam_double":
            second_direction = rng.choice((-1, 1))
            if not 0 <= player_x + second_direction * 180 <= 900:
                second_direction *= -1
            self.secondary_target_x = player_x + second_direction * 180
        self.state = "telegraph"
        # 페이즈 배율은 여기서 한 번만 곱한다. 매 프레임 곱하면 고정 타임스텝 타이밍이 흔들린다
        # 보스 2는 부서진 팔 수만큼 더 빨라진다 (보스 1은 배율 1 — 계산 결과가 전과 같다)
        self.current_telegraph = telegraph_duration(
            pattern, phase, self.rage_scale() * self.telegraph_extra.get(phase, 1.0)
        )
        self.timer = self.current_telegraph
        self.telegraph_elapsed = 0.0

    @property
    def current_lean_x(self):
        """지금 상체가 기운 양(논리 x). 그리기 전용. 양 끝에서 부드럽게 감속한다."""
        t = self.lean_progress
        return self.charge_lean_x * t * t * (3.0 - 2.0 * t)

    def telegraph_is_visible(self):
        if self.state != "telegraph" or self.current_pattern is None:
            return False

        intervals = PATTERNS[self.current_pattern]["telegraph_blink"]
        # 깜빡임 간격도 줄어든 예고 시간에 맞춰 같은 비율로 줄인다 (1페이즈는 배율 1)
        ratio = self.current_telegraph / PATTERNS[self.current_pattern]["telegraph"]
        intervals = tuple(interval * ratio for interval in intervals) if ratio != 1.0 else intervals
        elapsed = min(self.telegraph_elapsed, sum(intervals))
        for interval_index, interval_duration in enumerate(intervals):
            if elapsed < interval_duration:
                return interval_index == len(intervals) - 1 or interval_index % 2 == 1
            elapsed -= interval_duration
        return True

    def _collect_attacks(self, elapsed):
        pattern = PATTERNS[self.current_pattern]
        attacks = []
        hit_times = pattern["hit_times"]
        while (
            self.next_hit_index < len(hit_times)
            and elapsed + 1e-9 >= hit_times[self.next_hit_index]
        ):
            target_x = self.target_x
            target_lane = self.target_lane
            if self.current_pattern == "slam_double" and self.next_hit_index == 1:
                target_x = self.secondary_target_x
                target_lane = "platform_1"
            attacks.append(
                BossAttack(
                    pattern=self.current_pattern,
                    kind=pattern["kind"],
                    target_lane=target_lane,
                    target_x=target_x,
                    hitbox_width=pattern["hitbox_width"],
                    hit_index=self.next_hit_index,
                )
            )
            if self.current_pattern in ("slam", "slam_double"):
                # 같은 x의 뒷줄 타격을 SLAM_REAR_DELAY 뒤로 예약한다
                self.pending_rear_hits.append(
                    (
                        hit_times[self.next_hit_index] + SLAM_REAR_DELAY,
                        BossAttack(
                            pattern=self.current_pattern,
                            kind=pattern["kind"],
                            target_lane="platform_2",
                            target_x=target_x,
                            hitbox_width=pattern["hitbox_width"],
                            hit_index=self.next_hit_index,
                            delayed=True,
                        ),
                    )
                )
            self.next_hit_index += 1

        due = [hit for hit in self.pending_rear_hits if elapsed + 1e-9 >= hit[0]]
        if due:
            self.pending_rear_hits = [
                hit for hit in self.pending_rear_hits if hit not in due
            ]
            attacks.extend(attack for _, attack in due)
        return attacks
