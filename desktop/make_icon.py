# 用 Pillow 生成桌面应用多尺寸图标文件，图案与界面 favicon 保持一致。
# @author tianjun
from pathlib import Path

from PIL import Image, ImageDraw

CANVAS_SIZE = 256
SUPERSAMPLE = 4
BACKGROUND = "#1a1a1a"
CORNER_RADIUS = 53
STROKE_WIDTH = 21
# 由 favicon 的 48×48 视图按 256/48 比例换算得到的 A 形折线与横线端点。
STROKE_POINTS = [(64, 181), (128, 64), (192, 181)]
CROSSBAR_POINTS = [(91, 139), (165, 139)]
ICON_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
OUTPUT_PATH = Path(__file__).resolve().parent / "asomforge.ico"


def _scaled(points: list[tuple[int, int]], factor: int) -> list[tuple[int, int]]:
    """按超采样倍率放大端点坐标，使缩小后的折线边缘更平滑。"""
    return [(x * factor, y * factor) for x, y in points]


def render_icon() -> Image.Image:
    """在透明画布上绘制深色圆角方块与白色 A 形折线，返回 256×256 图像。"""
    size = CANVAS_SIZE * SUPERSAMPLE
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1),
        radius=CORNER_RADIUS * SUPERSAMPLE,
        fill=BACKGROUND,
    )
    width = STROKE_WIDTH * SUPERSAMPLE
    draw.line(
        _scaled(STROKE_POINTS, SUPERSAMPLE), fill="white", width=width, joint="curve"
    )
    draw.line(_scaled(CROSSBAR_POINTS, SUPERSAMPLE), fill="white", width=width)
    return canvas.resize((CANVAS_SIZE, CANVAS_SIZE), Image.Resampling.LANCZOS)


def main() -> None:
    """生成图标并保存为包含多种尺寸的 ICO 文件，打印输出路径。"""
    image = render_icon()
    image.save(OUTPUT_PATH, format="ICO", sizes=ICON_SIZES)
    print(f"已生成图标：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()
