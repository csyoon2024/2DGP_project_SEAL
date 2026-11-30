"""보스 스프라이트 — 몸통 / 왼팔 / 오른팔 세 레이어 (tools/split_boss_sheet.py가 만든다).

시트 묶음(kind)이 둘이다: "boss1"(보스 1·3이 쓴다)과 "boss2"(보스 2). 함수와 Layout은 kind를
받고, 생략하면 "boss1"이다.

보스 1:

원본 Boss_smash.png(6×6칸, 칸 640×360, 36프레임)는 떠 있는 두 팔로 한쪽 팔을 내리찍는 동작 하나다.
레이어를 나눠 두면:
  - 내려찍기(slam)는 원본 프레임을 그대로 쓴다 (원본을 좌우 반전해 돌 팔이 화면 오른쪽 arm_r)
  - 다른 패턴은 팔 레이어를 어깨(팔 윗끝) 기준으로 돌리고 옮겨 포즈를 만든다
  - 부서진 팔만 회색으로 처지게, 조준한 팔만 빛나게 할 수 있다

보스 2:
원본 boss2_normal.png(같은 6×6칸 배치)는 대기 동작 하나다. 큰 주먹 둘이 어깨 위에 떠 있고
(팔꿈치 쪽 끝이 아래), 작은 집게 둘은 몸통 레이어에 붙어 있다 (분리 도구가 아래 팔 마디 끝까지 옮겨 붙인다). 내리찍기 원본
프레임이 없어서 모든 패턴을 주먹 레이어 회전으로 만든다 (기준점 = 주먹 아래 안쪽 끝, 팔꿈치).

좌표는 모두 원본 칸 좌표(px, 왼쪽 위 0). 그릴 때 scale(화면 px / 칸 px)을 곱한다.
"""

import json
import math
import os

import sdl2

import player_sprite

ASSET_DIR = os.path.dirname(os.path.abspath(__file__))
LAYERS = ("body", "arm_l", "arm_r")
CELL = (640, 360)
COLUMNS = 6
DOWNSAMPLE = player_sprite.DOWNSAMPLE

# 프레임 구간 (원본 smash 시트, 반전 후 기준)
IDLE_SEQUENCE = list(range(29, 36)) + list(range(0, 4))  # 거의 정지한 숨쉬기 — 왕복 재생
IDLE_FPS = 10
SMASH_RAISE = (4, 17)  # 오른팔을 들어 머리 위로 (12~17은 머리 위에서 멈춤)
SMASH_SWING = (18, 19)  # 휘둘러 내림
SMASH_IMPACT = 20  # 착탄 — 판정 순간
SMASH_RECOVER = (20, 28)  # 반동 후 대기 자세로
REFERENCE_FRAME = 0  # 회전으로 포즈를 만들 때 쓰는 팔 모양 (대기)

# 팔 회전 기준점 = 팔 윗끝(어깨 쪽 뾰족한 끝). 대기 프레임 경계 상자 위 가운데에서 조금 아래
ARM_PIVOT_DROP = 14
ARM_ATTACH_X_L = 52  # 왼팔을 오른쪽(몸 쪽)으로
ARM_ATTACH_X_R = -50  # 오른팔을 왼쪽(몸 쪽)으로 — 틈 42px보다 8px 더 (−40은 2px 틈이 남아 떨어져 보였다)
ARM_ATTACH_Y = 22  # 팔 윗끝을 어깨 높이로
# 사슬이 묶이는 땅 위치 (발 기준 좌우 거리, 칸 px) — 대기 자세 팔 바로 아래
CHAIN_ANCHOR_SPREAD = 200
# 팔을 몸통 어깨에 붙이는 이동량 (칸 px). 원본은 팔이 몸통과 떨어져 떠 있다
#   (대기 프레임 기준 왼팔 ~ 몸통 틈 43px, 오른팔 29px). 틈을 메우고 어깨 갑옷에 조금 겹치게
#   안쪽으로 당기고, 팔 윗끝이 어깨 높이에 오도록 아래로 내린다. 모든 포즈에 똑같이 더해져
#   팔 동작(들기·휘두르기)은 어깨를 기준으로 그대로 움직인다
ARM_ATTACH_OFFSET = {"arm_l": (ARM_ATTACH_X_L, ARM_ATTACH_Y), "arm_r": (ARM_ATTACH_X_R, ARM_ATTACH_Y)}
# 몸통 높이(발 ~ 어깨 위, 칸 px). 장면이 이 높이를 도형 보스와 같은 화면 높이에 맞춘다
BODY_HEIGHT = 264

# 보스 2 (boss2_normal.png)
BOSS2_IDLE_SEQUENCE = list(range(0, 36))  # 시트 전체가 대기 동작 — 왕복 재생 (끝과 처음이 이어지지 않는다)
BOSS2_IDLE_FPS = 12  # 왕복 한 번 약 6초: 주먹이 천천히 떴다 가라앉는다
# 주먹 회전 기준점 = 경계 상자 아래 안쪽 모서리에서 안쪽으로 이만큼 (팔꿈치 끝, 몸통 위 어깨 마디 옆)
BOSS2_PIVOT_IN = 16
BOSS2_PIVOT_UP = 20
# 주먹을 안쪽·아래로 당겨 팔꿈치 끝을 어깨 갑옷에 붙인다. 원본은 주먹이 어깨와 7~21px 떠 있어
#   팔이 몸과 끊겨 보였다 — 안쪽 26px(틈보다 조금 더, 어깨 갑옷에 살짝 겹친다), 아래 16px(팔꿈치가
#   어깨 마디 높이에 오게). 회전 기준(팔꿈치)과 함께 옮겨지므로 모든 포즈가 어깨에서 움직인다
BOSS2_ATTACH_OFFSET = {"arm_l": (26.0, 16.0), "arm_r": (-26.0, 16.0)}
# 사슬이 묶이는 땅 위치 — 두 주먹 가운데(발에서 약 ±215px) 바로 아래
BOSS2_CHAIN_ANCHOR_SPREAD = 215
# 발 ~ 어깨 갑옷 위 (가시 끝 제외). 보스 1과 비슷한 화면 크기가 되게
BOSS2_BODY_HEIGHT = 256

SHEET_SETS = {
    "boss1": {
        "prefix": "boss", "idle": IDLE_SEQUENCE, "idle_fps": IDLE_FPS, "attach": ARM_ATTACH_OFFSET,
        "anchor_spread": CHAIN_ANCHOR_SPREAD, "body_height": BODY_HEIGHT,
    },
    "boss2": {
        "prefix": "boss2", "idle": BOSS2_IDLE_SEQUENCE, "idle_fps": BOSS2_IDLE_FPS, "attach": BOSS2_ATTACH_OFFSET,
        "anchor_spread": BOSS2_CHAIN_ANCHOR_SPREAD, "body_height": BOSS2_BODY_HEIGHT,
    },
}

_states = {}


def is_available(kind="boss1"):
    if kind not in _states:
        _states[kind] = _load(kind) or False
    return bool(_states[kind])


def kind_for_boss(boss_id):
    """보스 번호 → 시트 묶음. 보스 2는 전용 시트(없으면 보스 1 시트로), 보스 1·3은 보스 1 시트."""
    if boss_id == 2 and is_available("boss2"):
        return "boss2"
    return "boss1"


def body_height(kind="boss1"):
    return SHEET_SETS[kind]["body_height"]


def torso_half(kind="boss1"):
    """핵 높이에서 잰 몸통 반폭 (칸 px, tools/split_boss_sheet.py가 기록). 장면이 판정 몸통 폭에 맞춘다."""
    return _states[kind]["torso_half"]


def _arm_pivot(kind, name, box):
    x0, y0, x1, y1 = box
    if kind == "boss2":
        # 주먹이 위를 향한다 — 아래 안쪽(몸 쪽) 끝이 팔꿈치
        x = x1 - BOSS2_PIVOT_IN if name == "arm_l" else x0 + BOSS2_PIVOT_IN
        return (x, y1 - BOSS2_PIVOT_UP)
    return ((x0 + x1) / 2, y0 + ARM_PIVOT_DROP)


def _load(kind):
    prefix = SHEET_SETS[kind]["prefix"]
    meta_path = os.path.join(ASSET_DIR, f"{prefix}_layers.json")
    if not os.path.exists(meta_path):
        return None
    with open(meta_path, encoding="utf-8") as fp:
        meta = json.load(fp)
    sheets = {}
    for name in LAYERS:
        path = os.path.join(ASSET_DIR, f"{prefix}_{name}.png")
        # 실루엣은 흰색으로 만들어 두고 그릴 때 색을 곱한다 (조준 발광, 피격 번쩍임)
        sheet = player_sprite.load_sheet(path, (255, 255, 255))
        if not sheet:
            return None
        sheets[name] = sheet
    frames = meta["frames"]
    pivots = {name: _arm_pivot(kind, name, frames[REFERENCE_FRAME]["boxes"][name]) for name in ("arm_l", "arm_r")}
    # 몸통 반폭 (핵 높이, 칸 px). 예전 메타에 없으면 대기 프레임 몸통 상자 반폭으로 대신한다
    x0, _, x1, _ = frames[REFERENCE_FRAME]["boxes"]["body"]
    torso = meta.get("torso_half", (x1 - x0) / 2)
    return {"sheets": sheets, "frames": frames, "foot": tuple(meta["foot"]), "pivots": pivots, "torso_half": torso}


def foot(kind="boss1"):
    return _states[kind]["foot"]


def frame_box(name, frame, kind="boss1"):
    return _states[kind]["frames"][frame]["boxes"][name]


def idle_frame(time, kind="boss1"):
    config = SHEET_SETS[kind]
    sequence = config["idle"]
    seq = sequence + sequence[-2:0:-1]  # 왕복
    return seq[int(time * config["idle_fps"]) % len(seq)]


def _lerp(a, b, t):
    return a + (b - a) * max(0.0, min(t, 1.0))


def _ease(t):
    t = max(0.0, min(t, 1.0))
    return t * t * (3.0 - 2.0 * t)


def _frame_lerp(span, t):
    first, last = span
    return int(round(_lerp(first, last, t)))


def compute_pose(pattern, state, t, idle_time, broken, lift=0.0, kind="boss1"):
    """레이어별 (프레임, 회전°, dx, dy). 회전은 화면 시계 방향이 +.

    pattern/state: 보스의 현재 패턴과 상태 (telegraph / active / recovery / rest …).
    t: 그 상태 안의 진행도 0~1. broken: 부서진 팔 이름 집합. lift: 유도탄 예고 때 몸을 드는 양 0~1.
    """
    if kind == "boss2":
        return _compute_pose_boss2(pattern, state, t, idle_time, broken, lift)
    base = idle_frame(idle_time)
    pose = {name: [base, 0.0, 0.0, 0.0] for name in LAYERS}

    def arm(name, angle, dx=0.0, dy=0.0):
        pose[name] = [REFERENCE_FRAME, angle, dx, dy]

    if pattern in ("slam", "slam_double") and state in ("telegraph", "active", "recovery"):
        # 원본 내리찍기 프레임 — 몸통과 두 팔 모두 같은 프레임(몸이 같이 흔들린다)
        if state == "telegraph":
            if t < 0.75:
                frame = _frame_lerp(SMASH_RAISE, t / 0.75)
            else:
                frame = _frame_lerp(SMASH_SWING, (t - 0.75) / 0.25)
        elif state == "active" and pattern == "slam":
            frame = SMASH_IMPACT
        elif state == "active":
            frame = _frame_lerp(SMASH_RECOVER, t * 0.6)
        else:
            frame = _frame_lerp(SMASH_RECOVER, t)
        for name in LAYERS:
            pose[name] = [frame, 0.0, 0.0, 0.0]
        if pattern == "slam_double":
            # 왼팔은 원본에 동작이 없어 회전으로 만든다: 예고 동안 수평 위로 들고,
            #   두 번째 타격(실행 시간의 2/3)에 내리꽂는다
            #   (82°·위로 8: 더 들면 앞줄 줌에서 주먹이 천장(615)을 넘는다)
            if state == "telegraph":
                arm("arm_l", _lerp(0, 82, _ease(t)), 0, _lerp(0, -8, _ease(t)))
            elif state == "active":
                drop = _ease((t - 0.45) / 0.22)
                arm("arm_l", _lerp(82, -8, drop), 0, _lerp(-8, 26, drop))
            else:
                arm("arm_l", _lerp(-8, 0, _ease(t)), 0, _lerp(26, 0, _ease(t)))
    elif pattern == "backhand" and state in ("telegraph", "active", "recovery"):
        # 왼팔: 수평으로 젖혔다가(예고) 몸 앞을 가로질러 오른쪽으로 쓸어친다(실행)
        if state == "telegraph":
            arm("arm_l", _lerp(0, 88, _ease(t)), 0, _lerp(0, 4, _ease(t)))
        elif state == "active":
            arm("arm_l", _lerp(88, -72, _ease(t)), _lerp(0, 60, _ease(t)), _lerp(4, 10, t))
        else:
            arm("arm_l", _lerp(-72, 0, _ease(t)), _lerp(60, 0, _ease(t)), _lerp(10, 0, t))
    elif pattern == "shockwave" and state in ("telegraph", "active", "recovery"):
        # 양팔을 수평으로 벌려 들었다가 땅으로 내리꽂는다
        if state == "telegraph":
            spread, rise = _ease(t), _ease(t)
            # 82°: 수평보다 조금 아래 — 더 벌리면 앞줄 줌(1.12)에서 주먹이 화면 밖으로 나간다
            arm("arm_l", 82 * spread, 22 * rise, -14 * rise)
            arm("arm_r", -82 * spread, -22 * rise, -14 * rise)
            pose["body"][3] = -10 * rise
        elif state == "active":
            slam = _ease(t * 2.0)
            arm("arm_l", _lerp(82, -6, slam), _lerp(22, 0, slam), _lerp(-14, 34, slam))
            arm("arm_r", _lerp(-82, 6, slam), _lerp(-22, 0, slam), _lerp(-14, 34, slam))
            pose["body"][3] = _lerp(-10, 8, slam)
        else:
            settle = _ease(t)
            arm("arm_l", _lerp(-6, 0, settle), 0, _lerp(34, 0, settle))
            arm("arm_r", _lerp(6, 0, settle), 0, _lerp(34, 0, settle))
            pose["body"][3] = _lerp(8, 0, settle)
    elif pattern == "charge" and state in ("telegraph", "active", "recovery"):
        # 팔을 몸 뒤로 당긴다. 몸 전체 기울기는 장면이 돌진 조준 기울기로 준다
        pull = _ease(t) if state == "telegraph" else (1.0 if state == "active" else 1.0 - _ease(t))
        arm("arm_l", -24 * pull, 18 * pull, -8 * pull)
        arm("arm_r", 24 * pull, -18 * pull, -8 * pull)
    if lift > 0:
        # 유도탄: 몸을 들고 팔을 살짝 벌린다 (핵이 빛나는 건 장면이 그린다)
        pose["body"][3] -= 14 * lift
        for name, sign in (("arm_l", 1), ("arm_r", -1)):
            if pose[name][0] != REFERENCE_FRAME or pose[name][1] == 0:
                arm(name, sign * 16 * lift, 0, -18 * lift)

    for name in broken:
        # 부서진 팔: 어깨에 붙은 채 바깥으로 조금 기울어 살짝 처진다
        #   (예전 46px 처짐은 팔 윗끝이 어깨에서 떨어져 보였다)
        sign = 1 if name == "arm_l" else -1
        pose[name] = [REFERENCE_FRAME, sign * 16.0, 0.0, 10.0]
    return pose


# 보스 2 포즈 각도 (도). 주먹이 팔꿈치 위로 서 있으므로 "바깥"(왼 주먹은 왼쪽, 오른 주먹은 오른쪽)
#   으로 돌리면 주먹이 옆으로 누웠다가 아래로 내려간다. 안쪽으로 돌리면 머리 위로 모인다
BOSS2_WINDUP_ANGLE = 25  # 내리치기 전 안쪽으로 젖혀 머리 위로 치켜든다
BOSS2_WINDUP_LIFT = 18  # 치켜들 때 위로 (칸 px) — 더 올리면 앞줄 줌에서 주먹이 천장을 넘는다
BOSS2_SMASH_ANGLE = 120  # 바깥으로 휘둘러 몸 옆 땅을 내리친다 (150이면 주먹이 몸통 안쪽으로 파고든다)
BOSS2_SMASH_DROP = 40  # 내리칠 때 아래로 — 주먹이 발 높이 근처에 닿는다
BOSS2_BACKHAND_WIND = 70  # 쓸어치기 예고: 왼 주먹을 바깥(왼쪽)으로 눕힌다
BOSS2_BACKHAND_SWEEP = 130  # 쓸어치기: 머리 앞을 지나 가슴 높이 오른쪽까지
BOSS2_BACKHAND_REACH = 150  # 쓸어치며 오른쪽으로 옮기는 거리 (칸 px) — 몸 앞을 가로지른다
BOSS2_CHARGE_ANGLE = 30  # 돌진: 주먹을 바깥 뒤로 젖힌다
BOSS2_BROKEN_ANGLE = 115  # 부서진 주먹: 바깥으로 쓰러져 몸 옆에 늘어진다
BOSS2_BROKEN_SHIFT = (20, 20)  # 부서진 주먹을 바깥·아래로 (칸 px) — 몸통·집게와 덜 겹치게
BOSS2_AWAKEN_ANGLE = 35  # 각성 포효: 주먹을 바깥으로 벌린다 (몸통을 활짝 드러내 핵이 보이게)
BOSS2_AWAKEN_LIFT = 20  # 각성 포효: 위로 치켜든다 (칸 px)


def _compute_pose_boss2(pattern, state, t, idle_time, broken, lift):
    base = idle_frame(idle_time, "boss2")
    pose = {name: [base, 0.0, 0.0, 0.0] for name in LAYERS}
    out = {"arm_l": -1, "arm_r": 1}  # 바깥으로 도는 회전 부호

    def arm(name, angle, dx=0.0, dy=0.0):
        pose[name] = [REFERENCE_FRAME, out[name] * angle, out[name] * dx, dy]

    def windup(name, k):
        arm(name, -BOSS2_WINDUP_ANGLE * k, 0, -BOSS2_WINDUP_LIFT * k)

    def smash(name, k):
        """k 0 = 치켜든 자세, 1 = 내리친 자세."""
        arm(name, _lerp(-BOSS2_WINDUP_ANGLE, BOSS2_SMASH_ANGLE, k), 0,
            _lerp(-BOSS2_WINDUP_LIFT, BOSS2_SMASH_DROP, k))

    def settle(name, k):
        """k 0 = 내리친 자세, 1 = 대기 자세."""
        arm(name, _lerp(BOSS2_SMASH_ANGLE, 0, k), 0, _lerp(BOSS2_SMASH_DROP, 0, k))

    if pattern == "awaken":
        # 각성 포효: 두 주먹을 치켜들어 바깥으로 벌리고 떤다. 끝 1/4에 대기 자세로 돌아온다
        k = _ease(t / 0.2) * (1.0 - _ease((t - 0.75) / 0.25))
        shiver = math.sin(t * 120.0) * 3.0 * k
        for name in ("arm_l", "arm_r"):
            arm(name, BOSS2_AWAKEN_ANGLE * k + shiver, 0, -BOSS2_AWAKEN_LIFT * k)
        pose["body"][3] = -12 * k
    elif pattern in ("slam", "slam_double") and state in ("telegraph", "active", "recovery"):
        # 오른 주먹: 예고 3/4 동안 치켜들고 마지막 1/4에 휘둘러 실행 시작에 착탄 (보스 1과 같은 박자)
        if state == "telegraph":
            if t < 0.75:
                windup("arm_r", _ease(t / 0.75))
            else:
                smash("arm_r", _ease((t - 0.75) / 0.25))
        elif state == "active":
            settle("arm_r", 0.0 if pattern == "slam" else 0.6 * _ease(t))
        else:
            settle("arm_r", _ease(t) if pattern == "slam" else _lerp(0.6, 1.0, _ease(t)))
        if pattern == "slam_double":
            # 왼 주먹: 예고 동안 치켜들고, 두 번째 타격(실행 시간의 2/3)에 내리꽂는다
            if state == "telegraph":
                windup("arm_l", _ease(t))
            elif state == "active":
                smash("arm_l", _ease((t - 0.45) / 0.22))
            else:
                settle("arm_l", _ease(t))
    elif pattern == "backhand" and state in ("telegraph", "active", "recovery"):
        # 왼 주먹: 바깥으로 눕혔다가(예고) 몸 앞을 가로질러 오른쪽으로 쓸어친다(실행)
        if state == "telegraph":
            arm("arm_l", BOSS2_BACKHAND_WIND * _ease(t), 0, 6 * _ease(t))
        elif state == "active":
            k = _ease(t)
            arm("arm_l", _lerp(BOSS2_BACKHAND_WIND, -BOSS2_BACKHAND_SWEEP, k),
                _lerp(0, -BOSS2_BACKHAND_REACH, k), _lerp(6, 10, t))
        else:
            k = _ease(t)
            arm("arm_l", _lerp(-BOSS2_BACKHAND_SWEEP, 0, k), _lerp(-BOSS2_BACKHAND_REACH, 0, k), _lerp(10, 0, t))
    elif pattern == "shockwave" and state in ("telegraph", "active", "recovery"):
        # 두 주먹을 머리 위로 치켜들었다가 양옆 땅으로 내리꽂는다
        if state == "telegraph":
            k = _ease(t)
            windup("arm_l", k)
            windup("arm_r", k)
            pose["body"][3] = -10 * k
        elif state == "active":
            k = _ease(t * 2.0)
            smash("arm_l", k)
            smash("arm_r", k)
            pose["body"][3] = _lerp(-10, 8, k)
        else:
            k = _ease(t)
            settle("arm_l", k)
            settle("arm_r", k)
            pose["body"][3] = _lerp(8, 0, k)
    elif pattern == "charge" and state in ("telegraph", "active", "recovery"):
        # 주먹을 바깥 뒤로 젖힌다. 몸 전체 기울기는 장면이 돌진 조준 기울기로 준다
        pull = _ease(t) if state == "telegraph" else (1.0 if state == "active" else 1.0 - _ease(t))
        arm("arm_l", BOSS2_CHARGE_ANGLE * pull, 0, -8 * pull)
        arm("arm_r", BOSS2_CHARGE_ANGLE * pull, 0, -8 * pull)
    if lift > 0:
        # 유도탄: 몸을 들고 주먹을 살짝 모아 치켜든다 (핵이 빛나는 건 장면이 그린다)
        pose["body"][3] -= 14 * lift
        for name in ("arm_l", "arm_r"):
            if pose[name][0] != REFERENCE_FRAME or pose[name][1] == 0:
                arm(name, -12 * lift, 0, -18 * lift)

    for name in broken:
        # 부서진 주먹: 바깥으로 쓰러져 몸 옆에 늘어진다
        arm(name, BOSS2_BROKEN_ANGLE, *BOSS2_BROKEN_SHIFT)
    return pose


def _rotate(x, y, degrees):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


class Layout:
    """한 프레임의 화면 배치. 레이어 그리기와 부위 좌표(SDL 좌표, 위가 0)를 함께 계산한다."""

    def __init__(self, pose, foot_screen, scale, global_angle, kind="boss1"):
        self.kind = kind
        self.state = _states[kind]
        self.attach = SHEET_SETS[kind]["attach"]
        self.pose = pose
        self.foot_screen = foot_screen  # SDL 좌표
        self.scale = scale
        self.global_angle = global_angle

    def _pivot(self, name):
        if name == "body":
            return self.state["foot"]
        frame, angle, _, _ = self.pose[name]
        if frame == REFERENCE_FRAME or angle != 0:
            return self.state["pivots"][name]
        return _arm_pivot(self.kind, name, self.box(name, frame))

    def box(self, name, frame):
        return self.state["frames"][frame]["boxes"][name]

    def to_screen(self, name, x, y):
        """레이어 name의 칸 좌표 한 점 → SDL 화면 좌표."""
        frame, angle, dx, dy = self.pose[name]
        px, py = self._pivot(name)
        fx, fy = self.state["foot"]
        # 1) 레이어 자체 회전(기준점 둘레) 2) 이동 3) 몸 전체 기울기(발 둘레) 4) 배율
        lx, ly = _rotate(x - px, y - py, angle)
        ax, ay = self.attach.get(name, (0.0, 0.0))
        cx, cy = px + dx + ax + lx - fx, py + dy + ay + ly - fy
        gx, gy = _rotate(cx, cy, self.global_angle)
        return self.foot_screen[0] + gx * self.scale, self.foot_screen[1] + gy * self.scale

    def draw(self, name, texture_key="sprite", color=None, alpha=255, offset_x=0.0, offset_y=0.0):
        """offset_x/offset_y: 그리기만 미는 화면 px (피격 밀림·조준 윤곽 — 판정·좌표 계산과 무관). y는 SDL 방향(아래 +)."""
        sheet = self.state["sheets"][name]
        texture = sheet[texture_key]
        if texture is None:
            return
        frame, angle, _, _ = self.pose[name]
        cell_w, cell_h = sheet["cell"]  # 다운샘플된 칸
        column, row = frame % COLUMNS, frame // COLUMNS
        source = sdl2.SDL_Rect(column * cell_w, row * cell_h, cell_w, cell_h)
        px, py = self._pivot(name)
        sx, sy = self.to_screen(name, px, py)
        dst = sdl2.SDL_FRect(
            sx - px * self.scale + offset_x, sy - py * self.scale + offset_y, CELL[0] * self.scale, CELL[1] * self.scale
        )
        center = sdl2.SDL_FPoint(px * self.scale, py * self.scale)
        r, g, b = color or (255, 255, 255)
        sdl2.SDL_SetTextureColorMod(texture, r, g, b)
        sdl2.SDL_SetTextureAlphaMod(texture, alpha)
        sdl2.SDL_RenderCopyExF(
            player_sprite._renderer(), texture, source, dst,
            self.global_angle + angle, center, sdl2.SDL_FLIP_NONE,
        )
        sdl2.SDL_SetTextureColorMod(texture, 255, 255, 255)
        sdl2.SDL_SetTextureAlphaMod(texture, 255)

    def box_points(self, name):
        frame = self.pose[name][0]
        x0, y0, x1, y1 = self.box(name, frame)
        return [self.to_screen(name, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]

    def center(self, name):
        frame = self.pose[name][0]
        x0, y0, x1, y1 = self.box(name, frame)
        return self.to_screen(name, (x0 + x1) / 2, (y0 + y1) / 2)

    def core(self):
        frame = self.pose["body"][0]
        cx, cy = self.state["frames"][frame]["core"]
        return self.to_screen("body", cx, cy)

    def chain_anchor(self, name):
        fx, fy = self.state["foot"]
        sign = -1 if name == "arm_l" else 1
        ax, _ = self.attach[name]
        gx, gy = _rotate(sign * SHEET_SETS[self.kind]["anchor_spread"] + ax, 0, self.global_angle)
        return self.foot_screen[0] + gx * self.scale, self.foot_screen[1] + gy * self.scale
