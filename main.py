import os
import sys

# 게임 코드는 src/에 있다. 코드끼리 이름만으로 불러 쓰므로(import boss 등) src/를 찾는 경로에 넣는다
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from game_framework import GameFramework  # noqa: E402
from scene_manager import SceneManager  # noqa: E402
from title_scene import TitleScene  # noqa: E402


def main():
    # 타이틀 → 전투(ArenaScene) → 보스 사이 화면(InterludeScene) → 전투 ...
    scene_manager = SceneManager()
    scene_manager.change_scene(TitleScene(scene_manager))
    game = GameFramework(scene_manager)
    game.run()


if __name__ == "__main__":
    main()
