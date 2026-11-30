"""Boss_smash.png를 몸통 / 왼팔 / 오른팔 레이어로 나눈다 (한 번 돌리는 도구).

시트: 3840×2160, 6×6칸, 칸 640×360, 36프레임. 골렘의 두 팔이 몸통과 떨어져 떠 있어서
프레임마다 연결 요소(불투명 픽셀 덩어리)로 나눌 수 있다.
  - 가장 큰 덩어리 = 몸통(다리 포함)
  - 남은 큰 덩어리 중 가장 오른쪽 = 금속 팔 (원본에서 항상 오른쪽에 가만히 있다)
  - 나머지 = 돌 팔 (내리찍기를 하는 팔)
  - 작은 부스러기는 가장 가까운 덩어리에 붙이고, 아주 작으면 버린다

부위 파괴 명세상 내려찍기는 화면 오른쪽 팔(arm_r)이므로 결과를 좌우 반전한다.
  반전 후: arm_r = 돌 팔(내려찍기), arm_l = 금속 팔.

출력 (프로젝트 폴더):
  boss_body.png, boss_arm_l.png, boss_arm_r.png — 원본과 같은 칸 배치, 좌우 반전
  boss_layers.json — 프레임별 레이어 경계 상자, 핵(붉은 빛) 위치, 발 위치, 몸통 반폭 (칸 좌표, 반전 후)
    torso_half: 대기 프레임(0)에서 핵 높이 가로줄의 몸통 반폭 — 핵에서 좌우로 이어진 불투명 구간.
      몸통 레이어 상자는 보스 2의 어깨 마디처럼 팔로 보이는 부분까지 들어가 넓다. 장면은 이 반폭을
      판정용 몸통 반폭에 맞춰 스프라이트 배율을 정한다 (몸통이 그려진 곳 = 핵 구역)

보스 2(boss2_normal.png, 같은 6×6칸 배치의 대기 동작): 몸통 + 떠 있는 덩어리 네 개
(위쪽 큰 주먹 둘, 아래쪽 작은 집게 둘).
  - 큰 주먹 둘 = 팔 레이어 (화면 왼쪽 arm_l, 오른쪽 arm_r) — 패턴을 휘두르고 부서지는 부위
  - 작은 집게 둘 = 몸통 레이어에 붙인다 (포즈를 따로 받지 않는다). 원본은 아래쪽 팔 마디와
    27~46px 떨어져 떠 있어 팔이 끊겨 보이므로, 집게를 claw_shift만큼 안쪽으로 옮겨 마디 끝에
    붙이고 몸통 뒤로 끼워 넣는다 (몸통 픽셀이 앞)
  - 좌우가 대칭이라 반전하지 않는다
  출력: boss2_body.png, boss2_arm_l.png, boss2_arm_r.png, boss2_layers.json

사용: .venv/Scripts/python.exe tools/split_boss_sheet.py [boss1|boss2]   (생략하면 boss1)
"""

import ctypes
import json
import os
import sys
from collections import deque

import sdl2
import sdl2.sdlimage as sdlimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLUMNS, ROWS = 6, 6
CELL_W, CELL_H = 640, 360
ALPHA_MIN = 16
SPECK_MAX = 60  # 반 해상도 픽셀 수가 이보다 작으면 부스러기
DROP_MAX = 6  # 이보다 작은 부스러기는 버린다
SPECK_REACH = 10  # 부스러기가 이보다 멀면(반 해상도 px) 어느 덩어리에도 붙이지 않는다


def load_rgba(path):
    surface = sdlimage.IMG_Load(path.encode("utf-8"))
    rgba = sdl2.SDL_ConvertSurfaceFormat(surface, sdl2.SDL_PIXELFORMAT_ABGR8888, 0)
    width, height, pitch = rgba.contents.w, rgba.contents.h, rgba.contents.pitch
    data = bytearray(ctypes.string_at(rgba.contents.pixels, pitch * height))
    return data, width, height, pitch


def label_cell(data, pitch, cx, cy):
    """반 해상도(2×2 중 하나라도 불투명) 마스크에서 연결 요소를 찾는다."""
    hw, hh = CELL_W // 2, CELL_H // 2
    mask = bytearray(hw * hh)
    for y in range(hh):
        r0 = (cy + 2 * y) * pitch
        r1 = r0 + pitch
        for x in range(hw):
            o = (cx + 2 * x) * 4 + 3
            if data[r0 + o] > ALPHA_MIN or data[r0 + o + 4] > ALPHA_MIN or data[r1 + o] > ALPHA_MIN or data[r1 + o + 4] > ALPHA_MIN:
                mask[y * hw + x] = 1
    labels = [0] * (hw * hh)
    comps = []
    for start in range(hw * hh):
        if not mask[start] or labels[start]:
            continue
        lab = len(comps) + 1
        labels[start] = lab
        queue = deque([start])
        count = sx = sy = 0
        minx, miny, maxx, maxy = hw, hh, 0, 0
        while queue:
            i = queue.popleft()
            x, y = i % hw, i // hw
            count += 1; sx += x; sy += y
            minx = min(minx, x); maxx = max(maxx, x); miny = min(miny, y); maxy = max(maxy, y)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < hw and 0 <= ny < hh:
                    j = ny * hw + nx
                    if mask[j] and not labels[j]:
                        labels[j] = lab
                        queue.append(j)
        comps.append({"label": lab, "count": count, "cx": sx / count, "cy": sy / count,
                      "box": (minx, miny, maxx, maxy)})
    return labels, comps, hw


def classify(comps):
    big = sorted((c for c in comps if c["count"] >= SPECK_MAX), key=lambda c: -c["count"])
    body = big[0]
    others = big[1:]
    metal = max(others, key=lambda c: c["cx"])
    stone = max((c for c in others if c is not metal), key=lambda c: c["count"])
    # 반전 후 화면 기준 이름: 돌 팔 → arm_r, 금속 팔 → arm_l
    role = {body["label"]: "body", metal["label"]: "arm_l", stone["label"]: "arm_r"}
    return attach_specks(comps, role, [body, metal, stone])


def classify_boss2(comps):
    big = sorted((c for c in comps if c["count"] >= SPECK_MAX), key=lambda c: -c["count"])
    body = big[0]
    fists = sorted(big[1:3], key=lambda c: c["cx"])  # 몸통 다음 큰 둘 = 주먹, 왼쪽부터
    claws = sorted(big[3:5], key=lambda c: c["cx"])  # 그다음 둘 = 집게 → 몸통 (옮겨서 붙인다)
    role = {body["label"]: "body", fists[0]["label"]: "arm_l", fists[1]["label"]: "arm_r",
            claws[0]["label"]: "claw_l", claws[1]["label"]: "claw_r"}
    return attach_specks(comps, role, [body, *fists, *claws])


def attach_specks(comps, role, anchors):
    # 나머지(큰 잡티 포함)는 아래 부스러기 규칙으로 — 가까우면 붙이고 멀면 버린다
    for c in comps:
        if c["label"] in role:
            continue
        if c["count"] < DROP_MAX:
            role[c["label"]] = None
            continue

        def box_gap(a):
            ax0, ay0, ax1, ay1 = a["box"]
            dx = max(ax0 - c["cx"], 0, c["cx"] - ax1)
            dy = max(ay0 - c["cy"], 0, c["cy"] - ay1)
            return (dx * dx + dy * dy) ** 0.5

        nearest = min(anchors, key=box_gap)
        # 덩어리에서 멀리 떨어진 부스러기(칸 끝의 잡티)는 버린다
        role[c["label"]] = role[nearest["label"]] if box_gap(nearest) <= SPECK_REACH else None
    return role


# 시트별 설정. core_reach: 핵을 찾는 높이(몸통 위끝에서 아래로 칸 px) —
#   보스 2는 방패 가운데 세로로 긴 붉은 틈이 핵이라 더 깊이 보고, 배의 붉은 빛(위끝 +190 아래)은 뺀다
SHEETS = {
    "boss1": {"source": "Boss_smash.png", "prefix": "boss", "flip": True, "classify": classify, "core_reach": 90},
    "boss2": {"source": "boss2_normal.png", "prefix": "boss2", "flip": False, "classify": classify_boss2,
              "core_reach": 130,
              # 집게를 옮기는 양 (칸 px). 가장 가까운 점 사이 틈(왼쪽 +42,+18 / 오른쪽 −28,−12)보다
              #   조금 더 — 집게 손잡이가 팔 마디 끝 뒤로 살짝 들어가 이어져 보인다
              "claw_shift": {"claw_l": (46, 14), "claw_r": (-34, -8)}},
}


def main(kind="boss1"):
    config = SHEETS[kind]
    data, width, height, pitch = load_rgba(os.path.join(ROOT, config["source"]))
    layers = {name: bytearray(len(data)) for name in ("body", "arm_l", "arm_r")}
    claw_layer = bytearray(len(data))  # 옮긴 집게 — 다 만든 뒤 몸통 뒤에 깐다
    claw_shift = config.get("claw_shift", {})
    meta = {"cell": [CELL_W, CELL_H], "columns": COLUMNS, "frames": []}
    for frame in range(COLUMNS * ROWS):
        col, row = frame % COLUMNS, frame // COLUMNS
        cx, cy = col * CELL_W, row * CELL_H
        labels, comps, hw = label_cell(data, pitch, cx, cy)
        if not comps:
            break
        role = config["classify"](comps)
        boxes = {}
        red_sum = []
        for y in range(CELL_H):
            src_row = (cy + y) * pitch
            lrow = (y // 2) * hw
            for x in range(CELL_W):
                o = src_row + (cx + x) * 4
                if data[o + 3] <= ALPHA_MIN:
                    continue
                lab = labels[lrow + x // 2]
                name = role.get(lab) if lab else None
                if name is None:
                    continue
                mx = CELL_W - 1 - x if config["flip"] else x  # 보스 1만 좌우 반전
                my = y
                target = layers.get(name)
                if name in claw_shift:
                    dx, dy = claw_shift[name]
                    mx, my = mx + dx, y + dy
                    if not (0 <= mx < CELL_W and 0 <= my < CELL_H):
                        continue
                    target, name = claw_layer, "body"
                d = (cy + my) * pitch + (cx + mx) * 4
                target[d:d + 4] = data[o:o + 4]
                if target is claw_layer:
                    continue  # 집게는 경계 상자·발 위치에 넣지 않는다 (좌우로 다르게 옮겨 발이 치우치지 않게)
                y_box = my
                b = boxes.setdefault(name, [mx, y_box, mx, y_box])
                b[0] = min(b[0], mx); b[1] = min(b[1], y_box); b[2] = max(b[2], mx); b[3] = max(b[3], y_box)
                if name == "body":
                    r, g, bl = data[o], data[o + 1], data[o + 2]
                    if r > 120 and r > g + 30 and r > bl + 30:  # 붉은 빛 (핵·혈관)
                        red_sum.append((mx, y))
        # 핵: 몸통 위쪽 가운데 축 근처의 붉은 픽셀 중심 (혈관은 몸통 아래·옆으로 퍼져 있다)
        bx0, by0, bx1, by1 = boxes["body"]
        axis = (bx0 + bx1) / 2
        near = [(x, y) for x, y in red_sum if abs(x - axis) < 40 and y < by0 + config["core_reach"]]
        core = [sum(x for x, _ in near) / len(near), sum(y for _, y in near) / len(near)] if near else None
        meta["frames"].append({"boxes": boxes, "core": core})
        print(frame, {k: tuple(v) for k, v in boxes.items()}, "core", core and [round(v) for v in core])
    # 옮긴 집게를 몸통 뒤에 깐다 (몸통이 비어 있는 곳만 채운다)
    body = layers["body"]
    for i in range(3, len(body), 4):
        if body[i] == 0 and claw_layer[i] > 0:
            body[i - 3:i + 1] = claw_layer[i - 3:i + 1]
    # 발: 몸통 경계 상자 아래 가운데의 평균 (모든 프레임에서 거의 같다)
    bottoms = [f["boxes"]["body"][3] for f in meta["frames"]]
    centers = [(f["boxes"]["body"][0] + f["boxes"]["body"][2]) / 2 for f in meta["frames"]]
    meta["foot"] = [sum(centers) / len(centers), max(bottoms)]
    body = layers["body"]
    core_x, core_y = (round(v) for v in meta["frames"][0]["core"])
    row = core_y * pitch  # 0번 칸(왼쪽 위)의 핵 높이 줄

    def solid(x):
        return 0 <= x < CELL_W and body[row + x * 4 + 3] > ALPHA_MIN

    left = right = core_x
    while solid(left - 1):
        left -= 1
    while solid(right + 1):
        right += 1
    meta["torso_half"] = (right - left) / 2
    with open(os.path.join(ROOT, f"{config['prefix']}_layers.json"), "w", encoding="utf-8") as fp:
        json.dump(meta, fp, indent=1)
    for name, buf in layers.items():
        surf = sdl2.SDL_CreateRGBSurfaceWithFormatFrom(
            (ctypes.c_ubyte * len(buf)).from_buffer(buf), width, height, 32, pitch,
            sdl2.SDL_PIXELFORMAT_ABGR8888,
        )
        sdlimage.IMG_SavePNG(surf, os.path.join(ROOT, f"{config['prefix']}_{name}.png").encode("utf-8"))
    print("foot", meta["foot"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "boss1")
