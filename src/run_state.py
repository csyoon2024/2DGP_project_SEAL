"""전투와 전투 사이에 이어지는 플레이어 상태 (한 번의 플레이 = 한 런)."""

import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class BattleRecord:
    """한 전투의 결과. ArenaScene이 처치 직후 만들어 InterludeScene에 넘긴다."""

    elapsed: float  # 전투 소요 시간(초). 사망 후 재시작한 시간도 포함한다
    hits_taken: int  # 피격 횟수 (무적·회피로 막은 공격은 세지 않는다)
    health_left: int
    max_health: int


@dataclass(frozen=True)
class Skill:
    skill_id: str
    name: str
    description: str  # 카드에 그대로 줄바꿈해서 쓴다


# 획득 기술 후보. 효과는 build_stats가 한곳에서 수치로 바꾼다 (전투 코드는 PlayerStats만 읽는다)
SKILL_POOL = (
    Skill("seal_strike", "봉인 강타", "강공격이 게이지를\n더 크게 밀어낸다"),
    Skill("swift_step", "질풍 회피", "회피 재사용 대기시간이\n짧아진다"),
    Skill("iron_will", "강철 의지", "최대 체력이\n1칸 늘어난다"),
    Skill("chain_echo", "쇠사슬 메아리", "기본 공격 3연속 적중 시\n게이지를 한 번 더 민다"),
    Skill("leap", "도약", "플랫폼 이동이\n더 빨라진다"),
    Skill("ward", "결계", "피격 시 밀리는\n게이지가 줄어든다"),
)
SKILL_CHOICE_COUNT = 3
# 전투 순서. 마지막(최종) 보스를 잡으면 엔딩 화면으로 간다 (보스가 더 생기면 여기에 추가)
BOSS_ORDER = (1, 2, 3)

# 봉인 의식(SealRiteScene) 보상: 감은 사슬 겹 수 → 다음 전투 시작 게이지 보정 (게이지 칸 단위, 1.0 = 100).
#   게이지는 0이 플레이어 승리 쪽이므로 다음 전투 시작값에서 이만큼 뺀다 (단독 전투 0.50 → 0.42 등).
#   0~1겹은 보정 없음 — 한두 번 맞힌 것으로는 이득이 없고, 끝까지 조여야 크게 남는다
SEAL_RITE_GAUGE_BONUS = {0: 0.0, 1: 0.0, 2: 0.08, 3: 0.08, 4: 0.15, 5: 0.25}


# ---------------------------------------------------------------------------
# 기술 효과 수치. 기본값은 각 모듈 상수(arena_scene / seal_gauge)에 있고, 여기는 기술을 끼웠을 때의 값
# ---------------------------------------------------------------------------
# 봉인 강타: 강공격 게이지 획득 0.12 → 0.18 (1.5배). 강공격은 기본 공격 3회 분량(0.12)을
#   0.70초에 밀어 시간당 효율이 기본 연타와 비슷했다 — 1.5배면 맞을 위험을 감수하고 쓸 이유가 생긴다.
#   기세 표의 +0.02씩 오르는 칸은 그대로 두고 표 전체를 +0.06 옮긴다 (기세 4 → 0.26)
SEAL_STRIKE_HEAVY_GAIN = 0.18
# 질풍 회피: 회피 쿨다운 0.5 → 0.3초. 회피 자체(0.35초)보다 짧아져 끝나자마자 거의 바로 다시 쓴다
SWIFT_STEP_DODGE_COOLDOWN = 0.3
# 강철 의지: 최대 체력 3 → 4. 한 대 더 버틴다. 얻는 순간 늘어난 칸만큼 지금 체력도 찬다
IRON_WILL_MAX_HEALTH = 4
# 도약: 레인 전환 0.25 → 0.15초, 쿨다운 0.6 → 0.4초. 예고(0.35초 이상)를 보고 뛰어도
#   0.2초가 남아 뒷줄 회피가 여유로워지고, 앞줄로 돌아와 다시 치기까지도 빨라진다
LEAP_LANE_SWITCH_DURATION = 0.15
LEAP_LANE_SWITCH_COOLDOWN = 0.4
# 결계: 피격 게이지 손실 0.15 → 0.10, 각성 중 0.20 → 0.14 (둘 다 약 2/3). 2페이즈 손실(0.18)도
#   같은 비율로 줄어든다 (SealGauge.hit_loss). 체력은 그대로 깎인다 — 게이지만 덜 밀린다
WARD_HIT_LOSS = 0.10
WARD_AWAKENED_HIT_LOSS = 0.14
# 쇠사슬 메아리: 기본 공격을 연속 3회 맞히면 3번째에 게이지를 0.06 더 민다 (기세 0 기본 공격 1.5회 분량).
#   부위 파괴 보상처럼 GAUGE_CHANGE_SCALE이 곱해진다. 피격·빗나감이면 카운트 0, 강공격은 세지 않는다
CHAIN_ECHO_HITS = 3
CHAIN_ECHO_GAUGE_BONUS = 0.06


@dataclass(frozen=True)
class PlayerStats:
    """보유 기술을 적용한 플레이어 유효 수치. 전투 시작 때 한 번 만들고 전투 중엔 바뀌지 않는다."""

    max_health: int
    dodge_cooldown: float
    lane_switch_duration: float
    lane_switch_cooldown: float
    heavy_attack_gain: float  # 기세 0 강공격 획득량 (기세 표는 이 값만큼 통째로 옮긴다)
    hit_loss: float  # 1페이즈 기준 피격 손실 (페이즈 배율은 SealGauge가 곱한다)
    awakened_hit_loss: float
    chain_echo: bool


def build_stats(skills) -> PlayerStats:
    """기본 상수에서 시작해 보유 스킬을 적용한 값을 돌려준다."""
    # 기본값은 원래 쓰던 상수 그대로 — 기술이 없으면 전과 완전히 같다
    from arena_scene import DODGE_COOLDOWN, LANE_SWITCH_COOLDOWN, LANE_SWITCH_DURATION, PLAYER_MAX_HEALTH
    from seal_gauge import SealGauge

    owned = {skill.skill_id for skill in skills}
    return PlayerStats(
        max_health=IRON_WILL_MAX_HEALTH if "iron_will" in owned else PLAYER_MAX_HEALTH,
        dodge_cooldown=SWIFT_STEP_DODGE_COOLDOWN if "swift_step" in owned else DODGE_COOLDOWN,
        lane_switch_duration=LEAP_LANE_SWITCH_DURATION if "leap" in owned else LANE_SWITCH_DURATION,
        lane_switch_cooldown=LEAP_LANE_SWITCH_COOLDOWN if "leap" in owned else LANE_SWITCH_COOLDOWN,
        heavy_attack_gain=SEAL_STRIKE_HEAVY_GAIN if "seal_strike" in owned else SealGauge.HEAVY_ATTACK_GAIN,
        hit_loss=WARD_HIT_LOSS if "ward" in owned else SealGauge.BOSS_HIT_LOSS,
        awakened_hit_loss=WARD_AWAKENED_HIT_LOSS if "ward" in owned else SealGauge.AWAKENED_HIT_LOSS,
        chain_echo="chain_echo" in owned,
    )


@dataclass
class RunState:
    skills: list = field(default_factory=list)  # 고른 Skill들, 고른 순서대로
    records: list = field(default_factory=list)  # 지난 전투들의 BattleRecord
    battles_cleared: int = 0
    # 보스별로 전투가 끝났을 때 부서져 있던 부위 이름 (boss_id → tuple).
    #   최종 보스전 1페이즈(FinalBossScene)에서 보스 1·2가 그 상태 그대로 다시 나온다
    broken_parts: dict = field(default_factory=dict)
    # 봉인 의식이 남긴 다음 전투 시작 게이지 보정 (한 번 쓰면 0으로 돌아간다)
    next_gauge_bonus: float = 0.0

    def skill_choices(self, rng=None):
        """아직 없는 기술 중 SKILL_CHOICE_COUNT개. 남은 게 모자라면 전체에서 뽑는다."""
        rng = rng or random.Random()
        owned = {skill.skill_id for skill in self.skills}
        pool = [skill for skill in SKILL_POOL if skill.skill_id not in owned]
        if len(pool) < SKILL_CHOICE_COUNT:
            pool = list(SKILL_POOL)
        return rng.sample(pool, SKILL_CHOICE_COUNT)

    def next_boss_id(self):
        return BOSS_ORDER[min(self.battles_cleared, len(BOSS_ORDER) - 1)]

    @staticmethod
    def is_final_boss(boss_id):
        return boss_id == BOSS_ORDER[-1]

    def record_battle(self, record):
        self.records.append(record)
        self.battles_cleared += 1

    def record_seal_rite(self, wraps):
        """봉인 의식 결과(감은 겹 수)를 다음 전투 보정으로 남긴다. 보정값을 돌려준다."""
        self.next_gauge_bonus = SEAL_RITE_GAUGE_BONUS[max(0, min(wraps, 5))]
        return self.next_gauge_bonus

    def take_gauge_bonus(self):
        """다음 전투가 시작될 때 한 번 꺼내 쓴다."""
        bonus, self.next_gauge_bonus = self.next_gauge_bonus, 0.0
        return bonus

    def record_broken_parts(self, boss_id, names):
        self.broken_parts[boss_id] = tuple(names)

    def broken_parts_of(self, boss_id):
        return self.broken_parts.get(boss_id, ())

    def add_skill(self, skill):
        self.skills.append(skill)
