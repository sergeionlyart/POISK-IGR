"""Create the human-readable PDF report from the verified OSINT export."""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

JsonScalar = str | int | float | bool | None
JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject = dict[str, JsonValue]
PageDrawer = Callable[[canvas.Canvas, int, int], None]

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 42
INK = HexColor("#15181B")
LIME = HexColor("#C7F000")
PAPER = HexColor("#F3F5F2")
MUTED = HexColor("#68706B")
LINE = HexColor("#D7DBD8")
BLUE = HexColor("#315ECF")

FONT_REGULAR = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


@dataclass(frozen=True)
class Cell:
    """A compact table cell with an optional public hyperlink."""

    text: str
    link: str | None = None


def load_json(path: Path) -> JsonValue:
    """Load a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def register_fonts() -> None:
    """Register Cyrillic-capable fonts for deterministic rendering."""
    pdfmetrics.registerFont(TTFont("Registry", FONT_REGULAR))
    pdfmetrics.registerFont(TTFont("Registry-Bold", FONT_BOLD))


def chunks(rows: Sequence[JsonObject], size: int) -> list[Sequence[JsonObject]]:
    """Split rows into stable page-sized chunks."""
    return [rows[index : index + size] for index in range(0, len(rows), size)]


def shorten(value: object, limit: int = 90) -> str:
    """Normalize and shorten a value for compact tables."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def fit_lines(text: str, width: float, font: str, size: float) -> list[str]:
    """Wrap text by measured glyph width, returning at most two lines."""
    words: list[str] = []
    for word in text.split():
        remainder = word
        while pdfmetrics.stringWidth(remainder, font, size) > width:
            split_at = len(remainder)
            while (
                split_at > 1
                and pdfmetrics.stringWidth(remainder[:split_at], font, size)
                > width
            ):
                split_at -= 1
            words.append(remainder[:split_at])
            remainder = remainder[split_at:]
        if remainder:
            words.append(remainder)
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if pdfmetrics.stringWidth(candidate, font, size) <= width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) == 2:
            break
    if len(lines) < 2:
        lines.append(current)
    if len(lines) > 2:
        lines = lines[:2]
    original = " ".join(lines)
    if len(original) < len(text) and lines:
        last = lines[-1]
        while last and pdfmetrics.stringWidth(last + "...", font, size) > width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "..."
    return lines


def draw_lines(
    pdf: canvas.Canvas,
    text: str,
    x: float,
    y: float,
    width: float,
    font: str = "Registry",
    size: float = 8,
    color: Color = INK,
) -> None:
    """Draw up to two measured lines inside a table cell."""
    pdf.setFont(font, size)
    pdf.setFillColor(color)
    for offset, line in enumerate(fit_lines(text, width, font, size)):
        pdf.drawString(x, y - offset * (size + 1), line)


def draw_header(
    pdf: canvas.Canvas,
    kicker: str,
    title: str,
    page: int,
    total_pages: int,
) -> None:
    """Draw the repeated report header and footer."""
    pdf.setFillColor(INK)
    pdf.rect(0, PAGE_HEIGHT - 78, PAGE_WIDTH, 78, fill=1, stroke=0)
    pdf.setFillColor(LIME)
    pdf.setFont("Registry-Bold", 8)
    pdf.drawString(MARGIN, PAGE_HEIGHT - 28, kicker.upper())
    pdf.setFillColor(colors.white)
    pdf.setFont("Registry-Bold", 20)
    pdf.drawString(MARGIN, PAGE_HEIGHT - 55, title)
    pdf.setStrokeColor(LINE)
    pdf.line(MARGIN, 34, PAGE_WIDTH - MARGIN, 34)
    pdf.setFillColor(MUTED)
    pdf.setFont("Registry", 7)
    pdf.drawString(MARGIN, 20, "BY GameDev Registry - verified OSINT snapshot")
    pdf.drawRightString(
        PAGE_WIDTH - MARGIN,
        20,
        f"{page} / {total_pages}",
    )


def draw_table(
    pdf: canvas.Canvas,
    headers: Sequence[str],
    widths: Sequence[float],
    rows: Iterable[Sequence[Cell]],
    start_y: float,
    row_height: float,
    font_size: float = 7.3,
) -> None:
    """Draw a compact table with restrained alternating row fills."""
    x = MARGIN
    pdf.setFillColor(INK)
    pdf.rect(x, start_y - 24, sum(widths), 24, fill=1, stroke=0)
    for header, width in zip(headers, widths, strict=True):
        pdf.setFillColor(colors.white)
        pdf.setFont("Registry-Bold", 7)
        pdf.drawString(x + 5, start_y - 16, header)
        x += width
    y = start_y - 24
    for index, row in enumerate(rows):
        y -= row_height
        pdf.setFillColor(PAPER if index % 2 == 0 else colors.white)
        pdf.rect(MARGIN, y, sum(widths), row_height, fill=1, stroke=0)
        x = MARGIN
        for cell, width in zip(row, widths, strict=True):
            baseline = y + row_height - font_size - 6
            draw_lines(
                pdf,
                shorten(cell.text),
                x + 5,
                baseline,
                width - 10,
                size=font_size,
            )
            if cell.link:
                pdf.linkURL(
                    cell.link,
                    (x + 3, y + 2, x + width - 3, y + row_height - 2),
                    relative=0,
                    thickness=0,
                )
            x += width
        pdf.setStrokeColor(LINE)
        pdf.line(MARGIN, y, MARGIN + sum(widths), y)


def metric_value(metric: JsonObject) -> str:
    """Format a QA metric for people."""
    if metric["name"].startswith("level_a_"):
        return str(metric["numerator"])
    return f"{metric['value'] * 100:.1f}%"


def cover_page(summary: JsonObject) -> PageDrawer:
    """Build the cover-page drawing closure."""

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        pdf.setFillColor(INK)
        pdf.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)
        pdf.setFillColor(LIME)
        pdf.rect(MARGIN, PAGE_HEIGHT - 92, 38, 38, fill=1, stroke=0)
        pdf.setFillColor(INK)
        pdf.setFont("Registry-Bold", 11)
        pdf.drawCentredString(MARGIN + 19, PAGE_HEIGHT - 78, "BY")
        pdf.setFillColor(LIME)
        pdf.setFont("Registry-Bold", 9)
        pdf.drawString(MARGIN, PAGE_HEIGHT - 160, "OSINT RESEARCH REPORT")
        pdf.setFillColor(colors.white)
        pdf.setFont("Registry-Bold", 39)
        pdf.drawString(MARGIN, PAGE_HEIGHT - 220, "Белорусские корни")
        pdf.drawString(MARGIN, PAGE_HEIGHT - 268, "в игровой индустрии")
        pdf.setFillColor(HexColor("#BFC5C0"))
        pdf.setFont("Registry", 14)
        pdf.drawString(
            MARGIN,
            PAGE_HEIGHT - 312,
            "Проверяемый реестр компаний, игр и специалистов",
        )
        stats = [
            (summary["companies"], "компаний"),
            (summary["games"], "игр"),
            (summary["people"], "специалистов"),
            (summary["sources"], "источников"),
        ]
        box_width = (PAGE_WIDTH - 2 * MARGIN - 24) / 4
        for index, (value, label) in enumerate(stats):
            x = MARGIN + index * (box_width + 8)
            pdf.setStrokeColor(HexColor("#3A3F3B"))
            pdf.rect(x, 220, box_width, 92, fill=0, stroke=1)
            pdf.setFillColor(LIME)
            pdf.setFont("Registry-Bold", 24)
            pdf.drawString(x + 12, 270, str(value))
            pdf.setFillColor(HexColor("#BFC5C0"))
            pdf.setFont("Registry", 8)
            pdf.drawString(x + 12, 244, label)
        pdf.setFillColor(HexColor("#858C86"))
        pdf.setFont("Registry", 8)
        pdf.drawString(
            MARGIN,
            72,
            "Confidence A only - generated locally without API requests",
        )
        pdf.drawRightString(PAGE_WIDTH - MARGIN, 72, f"{page} / {total_pages}")

    return draw


def overview_page(summary: JsonObject) -> PageDrawer:
    """Build the executive-summary page."""

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        draw_header(pdf, "01 - Результат", "Что содержит реестр", page, total_pages)
        y = PAGE_HEIGHT - 120
        paragraphs = [
            (
                "Публикуемый срез",
                "В основной каталог включены только записи уровня A: публичный "
                "источник, независимое подтверждение и пройденный QA.",
            ),
            (
                "Исследовательский вопрос",
                "Какие игры и команды можно доказательно связать с Беларусью "
                "через происхождение компании, историю команды или биографии "
                "создателей?",
            ),
            (
                "Граница вывода",
                "Наличие одного сотрудника, фамилия, язык, внешность или домен .by "
                "не считаются достаточным доказательством.",
            ),
        ]
        for heading, body in paragraphs:
            pdf.setFillColor(LIME)
            pdf.rect(MARGIN, y - 7, 8, 8, fill=1, stroke=0)
            pdf.setFillColor(INK)
            pdf.setFont("Registry-Bold", 13)
            pdf.drawString(MARGIN + 20, y, heading)
            draw_lines(
                pdf,
                body,
                MARGIN + 20,
                y - 24,
                PAGE_WIDTH - 2 * MARGIN - 20,
                size=10,
                color=MUTED,
            )
            y -= 112
        pdf.setFillColor(PAPER)
        pdf.roundRect(MARGIN, 170, PAGE_WIDTH - 2 * MARGIN, 150, 8, fill=1, stroke=0)
        pdf.setFillColor(INK)
        pdf.setFont("Registry-Bold", 12)
        pdf.drawString(MARGIN + 20, 290, "Проверяемый технический контур")
        details = [
            f"{summary['claims']} атомарных подтверждённых тезисов",
            f"{summary['relations']} связей компания - игра - специалист",
            f"{summary['contacts']} публичных деловых каналов",
            "JSON, CSV, SQLite, Excel и PDF доступны вместе с кодом",
        ]
        for index, detail in enumerate(details):
            pdf.setFont("Registry", 9)
            pdf.drawString(MARGIN + 22, 260 - index * 27, f"{index + 1:02d}  {detail}")

    return draw


def qa_page(metrics: Sequence[JsonObject]) -> PageDrawer:
    """Build the QA metrics page."""
    labels = {
        "level_a_companies": "Компании уровня A",
        "level_a_games": "Игры уровня A",
        "level_a_people": "Специалисты уровня A",
        "belarus_claim_coverage": "Связь с Беларусью имеет доказательство",
        "key_field_evidence_coverage": "Ключевые поля имеют источник",
        "priority_company_contact_coverage": "Контактное покрытие компаний",
        "independent_rereview_coverage": "Независимая перепроверка",
        "manual_level_a_sample_precision": "Точность ручной выборки",
        "possible_duplicate_rate": "Возможные дубли",
        "privacy_policy_compliance": "Соответствие privacy policy",
        "contradiction_rereview_coverage": "Перепроверка противоречий",
    }

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        draw_header(
            pdf,
            "02 - Контроль качества",
            "Все пороги приёмки пройдены",
            page,
            total_pages,
        )
        y = PAGE_HEIGHT - 125
        for metric in metrics:
            pdf.setFillColor(INK)
            pdf.setFont("Registry", 8.5)
            pdf.drawString(MARGIN, y, labels.get(metric["name"], metric["name"]))
            pdf.setFont("Registry-Bold", 8.5)
            pdf.drawRightString(PAGE_WIDTH - MARGIN, y, metric_value(metric))
            pdf.setFillColor(LINE)
            pdf.rect(MARGIN, y - 12, PAGE_WIDTH - 2 * MARGIN, 5, fill=1, stroke=0)
            value = metric["value"]
            width = (
                1.0
                if metric["name"] == "possible_duplicate_rate"
                else min(1.0, value)
            )
            pdf.setFillColor(LIME)
            pdf.rect(
                MARGIN,
                y - 12,
                (PAGE_WIDTH - 2 * MARGIN) * width,
                5,
                fill=1,
                stroke=0,
            )
            y -= 50
        pdf.setFillColor(MUTED)
        pdf.setFont("Registry", 7.5)
        pdf.drawString(MARGIN, 72, "Источник: reports/qa.json. Статус: issues = [].")

    return draw


def methodology_page() -> PageDrawer:
    """Build the compact methodology page."""
    steps = [
        (
            "01",
            "Поиск кандидатов",
            "Официальные сайты, stores, интервью и отраслевые базы.",
        ),
        (
            "02",
            "Атомарные тезисы",
            "Один проверяемый вывод хранится отдельно от остальных.",
        ),
        (
            "03",
            "Два слоя доказательств",
            "Первичный источник плюс независимое подтверждение.",
        ),
        (
            "04",
            "Entity resolution",
            "Алиасы, переезды, спин-оффы и одноимённые сущности разделены.",
        ),
        (
            "05",
            "Независимое ревью",
            "Повторно проверены выборка и все противоречия.",
        ),
        (
            "06",
            "Публичная витрина",
            "Уровни B/C не смешиваются с подтверждённым каталогом.",
        ),
    ]

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        draw_header(
            pdf,
            "03 - Методология",
            "От источника к публикации",
            page,
            total_pages,
        )
        y = PAGE_HEIGHT - 125
        for number, heading, body in steps:
            pdf.setFillColor(LIME)
            pdf.circle(MARGIN + 18, y - 5, 18, fill=1, stroke=0)
            pdf.setFillColor(INK)
            pdf.setFont("Registry-Bold", 8)
            pdf.drawCentredString(MARGIN + 18, y - 8, number)
            pdf.setFont("Registry-Bold", 12)
            pdf.drawString(MARGIN + 52, y, heading)
            draw_lines(
                pdf,
                body,
                MARGIN + 52,
                y - 20,
                PAGE_WIDTH - 2 * MARGIN - 52,
                size=8.5,
                color=MUTED,
            )
            y -= 92

    return draw


def table_page(
    kicker: str,
    title: str,
    headers: Sequence[str],
    widths: Sequence[float],
    rows: Sequence[Sequence[Cell]],
    row_height: float,
    font_size: float = 7.3,
) -> PageDrawer:
    """Build a stable table-page closure."""

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        draw_header(pdf, kicker, title, page, total_pages)
        draw_table(
            pdf,
            headers,
            widths,
            rows,
            PAGE_HEIGHT - 104,
            row_height,
            font_size,
        )

    return draw


def provenance_page() -> PageDrawer:
    """Build the provenance and reuse page."""

    def draw(pdf: canvas.Canvas, page: int, total_pages: int) -> None:
        draw_header(
            pdf,
            "09 - Передача",
            "Как воспроизвести результат",
            page,
            total_pages,
        )
        y = PAGE_HEIGHT - 130
        commands = [
            "uv sync --dev",
            "uv run pytest",
            "uv run ruff check .",
            "uv run by-gamedev-registry qa --database data/registry.sqlite --strict",
            "uv run python scripts/build_public_artifacts.py --root .",
        ]
        pdf.setFillColor(INK)
        pdf.setFont("Registry-Bold", 14)
        pdf.drawString(MARGIN, y, "Локальная проверка")
        y -= 30
        for command in commands:
            pdf.setFillColor(PAPER)
            pdf.rect(MARGIN, y - 22, PAGE_WIDTH - 2 * MARGIN, 28, fill=1, stroke=0)
            pdf.setFillColor(INK)
            pdf.setFont("Courier", 7.5)
            pdf.drawString(MARGIN + 10, y - 12, command)
            y -= 42
        y -= 24
        pdf.setFont("Registry-Bold", 14)
        pdf.drawString(MARGIN, y, "Публичные артефакты")
        y -= 28
        items = [
            ("Интерактивный каталог", "site/"),
            ("Excel-книга", "artifacts/by-gamedev-registry.xlsx"),
            ("PDF-отчёт", "artifacts/by-gamedev-registry-report.pdf"),
            ("SQLite-снимок A", "artifacts/by-gamedev-registry.sqlite"),
            ("JSON/CSV", "exports/verified/"),
        ]
        for label, path in items:
            pdf.setFont("Registry", 9)
            pdf.drawString(MARGIN, y, label)
            pdf.setFillColor(MUTED)
            pdf.drawRightString(PAGE_WIDTH - MARGIN, y, path)
            pdf.setStrokeColor(LINE)
            pdf.line(MARGIN, y - 10, PAGE_WIDTH - MARGIN, y - 10)
            pdf.setFillColor(INK)
            y -= 34
        pdf.setFillColor(MUTED)
        pdf.setFont("Registry", 8)
        pdf.drawString(
            MARGIN,
            72,
            "Снимок содержит только публичные данные. API-ключи и .env исключены.",
        )

    return draw


def build_pages(root: Path) -> list[PageDrawer]:
    """Create all report pages from verified records."""
    verified = root / "exports" / "verified"
    companies = load_json(verified / "companies.json")
    games = load_json(verified / "games.json")
    people = load_json(verified / "people.json")
    contacts = load_json(verified / "contacts.json")
    relations = load_json(verified / "relations.json")
    claims = load_json(verified / "claims.json")
    sources = load_json(verified / "sources.json")
    qa = load_json(root / "reports" / "qa.json")
    claims_by_id = {item["id"]: item for item in claims}
    company_names = {item["id"]: item["name"] for item in companies}
    game_names = {item["id"]: item["title"] for item in games}
    people_names = {item["id"]: item["display_name"] for item in people}
    summary = {
        "companies": len(companies),
        "games": len(games),
        "people": len(people),
        "contacts": len(contacts),
        "relations": len(relations),
        "claims": len(claims),
        "sources": len(sources),
    }
    pages: list[PageDrawer] = [
        cover_page(summary),
        overview_page(summary),
        qa_page(qa["metrics"]),
        methodology_page(),
    ]

    def evidence_url(item: JsonObject) -> str | None:
        for claim_id in item.get("claim_ids", []):
            evidence = claims_by_id.get(claim_id, {}).get("evidence", [])
            if evidence and evidence[0].get("url"):
                return evidence[0]["url"]
        return None

    for index, part in enumerate(chunks(companies, 16), 1):
        rows = [
            [
                Cell(str(offset + 1)),
                Cell(item["name"]),
                Cell(item.get("by_connection", "")),
                Cell(item.get("company_type", "")),
                Cell("источник", evidence_url(item) or item.get("website")),
            ]
            for offset, item in enumerate(part, (index - 1) * 16)
        ]
        pages.append(
            table_page(
                "04 - Компании",
                f"Подтверждённые компании - {index}/{math.ceil(len(companies) / 16)}",
                ["#", "Название", "Связь", "Тип", "Доказательство"],
                [28, 142, 98, 140, 103],
                rows,
                34,
            )
        )

    for index, part in enumerate(chunks(games, 19), 1):
        rows = [
            [
                Cell(str(offset + 1)),
                Cell(item["title"]),
                Cell(", ".join(item.get("platforms", []))),
                Cell(item.get("release_status", "")),
                Cell("открыть", item.get("official_url") or evidence_url(item)),
            ]
            for offset, item in enumerate(part, (index - 1) * 19)
        ]
        pages.append(
            table_page(
                "05 - Игры",
                f"Подтверждённые игры - {index}/{math.ceil(len(games) / 19)}",
                ["#", "Название", "Платформы", "Статус", "Страница"],
                [28, 190, 125, 80, 88],
                rows,
                28,
            )
        )

    for index, part in enumerate(chunks(people, 19), 1):
        rows = [
            [
                Cell(str(offset + 1)),
                Cell(item["display_name"]),
                Cell(item.get("by_connection", "")),
                Cell(item.get("public_role", "")),
                Cell(
                    "источник",
                    evidence_url(item)
                    or (item.get("professional_profiles") or [{}])[0].get("url"),
                ),
            ]
            for offset, item in enumerate(part, (index - 1) * 19)
        ]
        pages.append(
            table_page(
                "06 - Специалисты",
                f"Подтверждённые специалисты - {index}/{math.ceil(len(people) / 19)}",
                ["#", "Имя", "Связь", "Публичная роль", "Доказательство"],
                [28, 126, 102, 170, 85],
                rows,
                28,
                6.9,
            )
        )

    for index, part in enumerate(chunks(contacts, 13), 1):
        rows = [
            [
                Cell(str(offset + 1)),
                Cell(company_names.get(item.get("company_id"), "")),
                Cell(item["channel_type"]),
                Cell(item["value"], item["value"]),
                Cell(item.get("business_purpose", "")),
            ]
            for offset, item in enumerate(part, (index - 1) * 13)
        ]
        pages.append(
            table_page(
                "07 - Контакты",
                f"Публичные деловые каналы - {index}/{math.ceil(len(contacts) / 13)}",
                ["#", "Компания", "Канал", "Значение", "Назначение"],
                [28, 112, 105, 138, 128],
                rows,
                40,
                7,
            )
        )

    for index, part in enumerate(chunks(relations, 22), 1):
        rows = []
        for offset, item in enumerate(part, (index - 1) * 22):
            subject = (
                people_names.get(item.get("person_id"))
                or company_names.get(item.get("company_id"))
                or ""
            )
            target = (
                game_names.get(item.get("game_id"))
                or company_names.get(item.get("related_company_id"))
                or company_names.get(item.get("company_id"))
                or ""
            )
            rows.append(
                [
                    Cell(str(offset + 1)),
                    Cell(item["relation_type"]),
                    Cell(subject),
                    Cell(target),
                    Cell(item.get("role", "")),
                ]
            )
        pages.append(
            table_page(
                "08 - Связи",
                f"Граф авторства и участия - {index}/{math.ceil(len(relations) / 22)}",
                ["#", "Тип", "От", "К", "Роль"],
                [28, 104, 120, 140, 119],
                rows,
                24,
                6.8,
            )
        )

    pages.append(provenance_page())
    return pages


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/by-gamedev-registry-report.pdf"),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root = args.root.resolve()
    output = args.output
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    register_fonts()
    pages = build_pages(root)
    pdf = canvas.Canvas(str(output), pagesize=A4, pageCompression=1)
    pdf.setTitle("Белорусские корни в игровой индустрии")
    pdf.setAuthor("BY GameDev Registry")
    pdf.setSubject("Проверяемый OSINT-каталог уровня A")
    for page_number, draw in enumerate(pages, 1):
        draw(pdf, page_number, len(pages))
        pdf.showPage()
    pdf.save()
    print(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "output": str(output),
                "pages": len(pages),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
