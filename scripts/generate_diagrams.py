"""Generate static PNG architecture diagrams for the registry."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1600
HEIGHT = 900
BACKGROUND = "#F6F7F9"
INK = "#18202A"
MUTED = "#5B6673"
BLUE = "#2563EB"
BLUE_LIGHT = "#DBEAFE"
GREEN = "#0F766E"
GREEN_LIGHT = "#CCFBF1"
AMBER = "#B45309"
AMBER_LIGHT = "#FEF3C7"
RED = "#B91C1C"
RED_LIGHT = "#FEE2E2"
WHITE = "#FFFFFF"


def font(
    size: int,
    *,
    bold: bool = False,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a common local font without adding it to the repository."""

    names = (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
        if bold
        else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def box(
    draw: ImageDraw.ImageDraw,
    bounds: tuple[int, int, int, int],
    title: str,
    lines: Iterable[str],
    *,
    fill: str,
    outline: str,
) -> None:
    """Draw one labeled rounded component box."""

    left, top, right, bottom = bounds
    draw.rounded_rectangle(
        bounds,
        radius=24,
        fill=fill,
        outline=outline,
        width=3,
    )
    draw.text((left + 28, top + 24), title, font=font(28, bold=True), fill=INK)
    y = top + 72
    for line in lines:
        draw.text((left + 28, y), line, font=font(20), fill=MUTED)
        y += 31


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    *,
    color: str = MUTED,
    width: int = 4,
) -> None:
    """Draw a straight arrow between components."""

    draw.line((start, end), fill=color, width=width)
    x, y = end
    if abs(end[0] - start[0]) >= abs(end[1] - start[1]):
        direction = 1 if end[0] > start[0] else -1
        points = [(x, y), (x - 16 * direction, y - 10), (x - 16 * direction, y + 10)]
    else:
        direction = 1 if end[1] > start[1] else -1
        points = [(x, y), (x - 10, y - 16 * direction), (x + 10, y - 16 * direction)]
    draw.polygon(points, fill=color)


def draw_interactions(path: Path) -> None:
    """Render the manager-style specialist interaction graph."""

    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.text((70, 45), "Agent interactions", font=font(42, bold=True), fill=INK)
    draw.text(
        (70, 102),
        "Root owns the final decision; specialists return strict JSON only.",
        font=font(23),
        fill=MUTED,
    )

    root_bounds = (555, 185, 1045, 355)
    box(
        draw,
        root_bounds,
        "Root / Orchestrator",
        ("plans bounded batches", "maximum 3 concurrent specialists"),
        fill=BLUE_LIGHT,
        outline=BLUE,
    )

    specialist_boxes = (
        ((70, 455, 430, 650), "Discovery", ("multilingual search", "candidate JSON")),
        (
            (455, 455, 815, 650),
            "Verification",
            ("companies + credits", "people + contacts"),
        ),
        (
            (840, 455, 1200, 650),
            "Entity resolution",
            ("aliases + conflicts", "manual merge gate"),
        ),
        (
            (1225, 455, 1530, 650),
            "QA reviewer",
            ("evidence + privacy", "publish / queue"),
        ),
    )
    colors = (
        (GREEN_LIGHT, GREEN),
        (GREEN_LIGHT, GREEN),
        (AMBER_LIGHT, AMBER),
        (RED_LIGHT, RED),
    )
    for (bounds, title, lines), (fill, outline) in zip(
        specialist_boxes,
        colors,
        strict=True,
    ):
        box(draw, bounds, title, lines, fill=fill, outline=outline)
        center_x = (bounds[0] + bounds[2]) // 2
        arrow(draw, (800, root_bounds[3]), (center_x, bounds[1] - 8), color=outline)

    writer_bounds = (470, 735, 1130, 840)
    box(
        draw,
        writer_bounds,
        "Deterministic validator + single SQLite writer",
        ("transactional import • local trace • JSON/CSV export",),
        fill=WHITE,
        outline=INK,
    )
    for bounds, _, _ in specialist_boxes:
        center_x = (bounds[0] + bounds[2]) // 2
        arrow(draw, (center_x, bounds[3] + 5), (800, writer_bounds[1] - 8))

    image.save(path, format="PNG", optimize=True)


def draw_sequence(path: Path) -> None:
    """Render the evidence-first publication sequence."""

    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.text((70, 45), "Evidence-first sequence", font=font(42, bold=True), fill=INK)
    draw.text(
        (70, 102),
        "Model output is a candidate; deterministic checks decide what is stored.",
        font=font(23),
        fill=MUTED,
    )

    actors = ("Root", "Specialist", "Validator", "SQLite", "Exporter")
    x_positions = (145, 455, 790, 1110, 1420)
    for actor, x in zip(actors, x_positions, strict=True):
        draw.text((x - 55, 165), actor, font=font(24, bold=True), fill=INK)
        draw.line((x, 215, x, 825), fill="#CBD5E1", width=3)

    steps = (
        (145, 455, 270, "bounded task + schema"),
        (455, 790, 360, "candidate batch"),
        (790, 455, 450, "validation errors"),
        (790, 1110, 545, "validated transaction"),
        (1110, 790, 635, "commit result + trace"),
        (790, 1420, 725, "verified view"),
        (1420, 145, 805, "SQLite + JSON + CSV report"),
    )
    for start_x, end_x, y, label in steps:
        arrow(draw, (start_x, y), (end_x, y), color=BLUE)
        text_width = draw.textlength(label, font=font(18))
        draw.rounded_rectangle(
            (
                (start_x + end_x - text_width) / 2 - 12,
                y - 35,
                (start_x + end_x + text_width) / 2 + 12,
                y - 8,
            ),
            radius=8,
            fill=WHITE,
        )
        draw.text(
            ((start_x + end_x - text_width) / 2, y - 33),
            label,
            font=font(18),
            fill=MUTED,
        )

    image.save(path, format="PNG", optimize=True)


def main() -> None:
    """Generate both documentation diagrams."""

    root = Path(__file__).resolve().parents[1]
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    draw_interactions(docs / "agent-interactions.png")
    draw_sequence(docs / "agent-sequence.png")


if __name__ == "__main__":
    main()
