# 2DGP_project_SEAL

## Seal Prototype

A pico2d prototype for the two-lane perspective arena described in `PRD.md`.
The current build uses colored geometry as temporary art and opens directly to
the arena layout.

### Run

```powershell
python -m pip install -r requirements.txt
python main.py
```

### 폴더 구조

```
2DGP_project_SEAL/
├─ main.py              실행 파일 — src/를 찾는 경로에 넣고 게임을 연다
├─ audit.py             Git 활동 보고서 생성기 (수업 제공 — 맨 위에 있어야 한다)
├─ git-audit-report.html  audit.py가 만든 보고서
├─ PRD.md, BOSS1_SPEC.md, PATTERN_BALANCE.xlsx, *.pptx   기획·명세·발표 자료
├─ src/                 게임 코드 (아래 설명에 나오는 *.py는 모두 여기)
├─ assets/              게임이 읽는 파일
│  ├─ sprites/          플레이어·보스 스프라이트, 보스 레이어 json
│  │  └─ source/        보스 원본 시트 (tools/split_boss_sheet.py 입력)
│  ├─ sfx/              효과음 wav (tools/make_sfx.py · tools/import_sfx.py가 만든다)
│  ├─ sfx_src/          효과음 녹음 재료 mp3 (짧은 이름으로 복사본)
│  ├─ music/            배경음
│  └─ ui/               메뉴 테두리 (Kenney, 라이선스 assets/KENNEY_LICENSE.txt)
├─ tools/               한 번 돌리는 도구 (합성 효과음 make_sfx, 녹음 효과음 변환, 보스 시트 분리)
└─ resources/           내려받은 원본 묶음 — 게임은 직접 읽지 않는다
   ├─ sound_originals/  원래 이름 그대로의 mp3
   └─ kenney/           Kenney 에셋 묶음 (폴더 + zip)
```

### Hit feedback

타격 연출 수치는 모두 `arena_scene.py` 위쪽의 "타격 피드백"과 "부위 파괴 연출" 상수에 모여 있다.
연출 전용이라 판정 범위·게이지·패턴 타이밍·부위 내구도와는 무관하다.

| 상황 | 히트스톱 | 흔들림 |
|---|---|---|
| 기본 공격 적중 | 0.05초 | 4px / 0.08초 |
| 강공격 적중 | 0.10초 | 8px / 0.15초 |
| 플레이어 피격 | 0.12초 | 12px / 0.20초 |
| 보스 공격 착탄 | — | 10px / 0.15초 |
| 부위 파괴 | 0.20초 | 18px / 0.35초 |

히트스톱 동안 게임 로직(플레이어·보스·게이지·전투 시간)은 멈추고 그리기·흔들림·번쩍임만 돈다.
맞은 부위는 0.06초 하얗게 번쩍이고 타격 방향으로 6px 밀렸다 0.12초에 돌아온다 (보스 위치는 그대로).
부위를 부수면 화면이 하얗게 번쩍이고, 사슬 조각 8~12개가 사방으로 흩어지고, 팔이 붉게 번쩍인 뒤
회색으로 가라앉으며, 그 팔이 쓰던 패턴 이름이 "내리찍기 봉인"처럼 1초간 화면 가운데에 뜬다.

### Sound

효과음 24개(wav)는 `assets/sfx/`에 들어 있다. 16개는 `tools/make_sfx.py`가 표준 라이브러리만으로
합성하고(22050Hz·16비트·모노, 씨앗 고정이라 다시 돌려도 같은 파일), 8개(기본 공격 칼바람 둘,
강공격 휘두름, 기본·강공격 적중, 보스 착탄, 회피, 부위 파괴)는 `tools/import_sfx.py`가
`assets/sfx_src/`의 녹음 mp3에서 앞쪽 무음을 자르고 길이를 맞춰 만든다 (부위 파괴는 합성 사슬
끊김 위에 돌 무너지는 녹음을 얹는다). 배경음은 `assets/music/ambience.mp3`를 `music.py`가
게임 내내 반복한다. 소리를 고쳤으면 둘 다 다시 돌린다.
메뉴 소리(이동·결정·일시정지)와 징글(게임 시작, 봉인 의식 결과 2겹 이상 / 0~1겹, 쓰러짐, 엔딩),
봉인 완료 소리는 어두운 분위기에 맞춰 낮은 종·단조 화음·쇠사슬 소리로 합성한다
(가장 낮은 음도 110Hz 안팎 — 노트북 스피커에서도 들리게).

```powershell
python tools/make_sfx.py
python tools/import_sfx.py
```

재생은 `sfx.py`가 한곳에서 맡는다. 게임 코드는 `sfx.play(이름)`으로 예약만 하고, 프레임마다
`sfx.flush()`가 모아서 낸다. 그래서 한 프레임에 같은 소리는 한 번만 난다. 부위 파괴·봉인은
가장 크게 나고 울리던 소리를 끊고 혼자 선다. 볼륨 균형은 `sfx.VOLUMES`에서 조절한다.
파일이 없거나 오디오 장치가 없으면 소리만 빠지고 게임은 그대로 돈다.

Use the left/right arrows or `A`/`D` to move. Left-click for a basic attack,
right-click for a heavy attack, either `Shift` key to dodge, and `Space` to switch platforms.
The fight starts on the rear platform.
Press `F1` to toggle the debug panel, `F2` to show collision boxes, `F3` to
toggle invulnerability, `F4` to reset the player, and `H` with the panel open to
test a hit. `F5` requests a phase jump, `[`/`]` adjust the debug gauge, `F6`
cycles a forced pattern, and `F7` toggles a fixed random seed. Press `Esc` to
pause (in fights, the seal rite, and the skill screen): continue, controls,
sound effects on/off, music on/off, back to title, or quit (the last two ask to confirm).
Boss 1 has two phases with slam, charge, shockwave, missile, and
double-slam patterns. Push the shared gauge to the left to clear each phase.

The game opens on a title screen with a menu (start, controls, quit; `Esc`
quits). Menus and panels use the Kenney Fantasy UI Borders frames
(`assets/ui/`, drawn by `ui_frame.py`; menus and the pause screen are in
`ui_menu.py`).

The room grows darker and redder with each boss (`ROOM_MOOD` in
`arena_scene.py`): boss 1 keeps the original blue-grey, boss 2 is tinged red,
and the final boss fight is a deep crimson. When boss 2's shield breaks it
awakens: it raises its fists and roars while red rays and shockwaves burst from
its core and the screen pulses blood red (2 s, while it does not attack), and
its exposed core keeps pulsing afterwards.

After a boss is
defeated you seal it in a chain rite (`seal_rite_scene.py`, it replaced the old
chase): the boss kneels in the middle, keeping the parts you broke, and a marker
sweeps back and forth along a bar under it. Press `Space` (or an attack button)
while the marker is inside the highlighted zone to wrap one more chain around the
boss; moving, dodging, and lane switching are disabled. There are five rounds,
each with a narrower zone and a faster marker (22% / 1.0x down to 8% / 2.0x), and
the boss resists harder each round (it shakes more, its core glows brighter, the
marker speed wavers by 15% from round 4, and the screen trembles in round 5). A
miss makes the boss thrash and shake one chain loose, and you retry that round;
three misses end the rite with whatever is wrapped. Wraps give the next fight a
head start on the gauge: 0-1 none, 2-3 +8, 4 +15, 5 +25 (full seal). The result
shows for 1.5 s. Then a results screen shows the fight time, hits taken, and remaining
health, then offers three skills: pick one with the left/right arrows (or the
mouse) and press `Enter` to start the next fight. Owned skills are listed under
the health pips and apply to every later fight (including all three phases of
the final boss):

| Skill | Effect |
|---|---|
| 봉인 강타 (seal strike) | Heavy-attack gauge push 0.12 → 0.18 |
| 질풍 회피 (swift step) | Dodge cooldown 0.5 → 0.3 s |
| 강철 의지 (iron will) | Max health 3 → 4 |
| 쇠사슬 메아리 (chain echo) | Every 3rd consecutive basic hit pushes the gauge 0.06 more (reset by a miss or getting hit) |
| 도약 (leap) | Lane switch 0.25 → 0.15 s, cooldown 0.6 → 0.4 s |
| 결계 (ward) | Gauge loss on hit 0.15 → 0.10 (awakened 0.20 → 0.14) |

Which part you hit depends on your logical x on the front platform, not on where
the arm is drawn (arms swing far in some poses). The core zone is derived from
the body's drawn half width (`BOSS_BODY_HALF_WIDTH` × boss scale ÷ logical px at
the boss depth, about 96) plus a 6-unit margin, so it is 348–552; the arms take
300–348 and 552–600. Your attack reaches the boss anywhere from 270 to 630 (the
zones plus `ATTACK_EDGE_MARGIN` 30), whichever way you are facing, since the boss
stands deeper in the screen and you strike forward. Once you aim at a part it stays aimed until you move 15
units past the boundary (`boss.AIM_HYSTERESIS`), and the aim marker and the hit
use the same value. The aimed part glows with a full outline whatever its pose
(arm = orange, core/armor = sky blue), and a marker of the same color sits under
your feet; out of range, neither is shown. The `F1` panel shows the aimed part,
your x, and the zone edges.

There are three bosses in order. Boss 1 lets you choose between breaking an arm
and hitting the core. Boss 2 hides its core behind armor that must be broken
first (arm breaks also chip the armor). Boss 3, the final boss, regrows broken
arms after 15 seconds (9 in its last phase), pulsing red for the last 3 seconds,
so breaking an arm buys a window to hit the core. Defeating boss 3 shows the
ending.

Boss sprites are split into body / left arm / right arm layers by
`tools/split_boss_sheet.py` (`boss1` from `assets/sprites/source/Boss_smash.png`,
`boss2` from `assets/sprites/source/boss2_normal.png`, output to
`assets/sprites/`; boss 2's two big fists are its arms and the small claws stay
on the body). Bosses 1 and 3 use the boss 1 sheet; boss 2 uses its own sheet,
and its attack poses are made by rotating the fists around the elbow.

The final boss fight has three phases (`final_boss_scene.py`). In phase 1 the
final boss stands dormant in the middle (only its core glows) while bosses 1 and
2 stand on either side, keeping the arms you broke in their own fights (boss 2's
armor stays broken). They take turns, so only one attack is ever telegraphed at
a time, with a 0.9-second gap and never the same boss three times in a row. Your
attacks and the aim marker apply to the boss nearer to you. Both push one shared
gauge, which starts at 30 instead of 50. Pushing it to your end triggers the
absorption: for 2 seconds you cannot act while the final boss chains both bosses,
drags them in, and swallows them in a white flash, growing 1.3x. Phases 2 and 3
are the solo final boss fight (its own phases 1 and 2). The old two-on-one scene
(`reseal_scene.py`) is kept but no longer used.

Debug: `F8`/`F9` break the left/right arm, `F10` cycles bosses 1 → 2 → 3,
`F11` skips the current fight or seal rite (in final phase 1 it starts the
absorption), `F12` jumps to the final boss fight, and
`K` turns all skills on or off (the `F1` panel shows the resulting values).