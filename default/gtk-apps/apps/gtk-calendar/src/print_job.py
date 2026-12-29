"""Print the visible month or week, including loaded events."""

from __future__ import annotations

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Pango, PangoCairo


def print_calendar(parent: Gtk.Window, title: str, body: str) -> None:
    pages = _paginate(body, 46)
    op = Gtk.PrintOperation()
    op.set_job_name(title)
    op.set_n_pages(max(len(pages), 1))
    op.set_embed_page_setup(True)
    op.set_unit(Gtk.Unit.POINTS)

    def draw(_op, ctx, page_nr):
        text = pages[page_nr] if page_nr < len(pages) else ""
        layout = ctx.create_pango_layout()
        layout.set_text(text, -1)
        layout.set_font_description(Pango.FontDescription("Sans 10"))
        layout.set_width(int(max(ctx.get_width() - 72, 1) * Pango.SCALE))
        cr = ctx.get_cairo_context()
        cr.move_to(36, 36)
        PangoCairo.show_layout(cr, layout)

    op.connect("draw-page", draw)
    op.run(Gtk.PrintOperationAction.PRINT_DIALOG, parent)


def calendar_text(
    title: str,
    cells: list[date],
    events_by_day: dict,
    weekday_names: tuple[str, ...],
) -> str:
    lines = [title, ""]
    for week_start in range(0, len(cells), 7):
        week = cells[week_start : week_start + 7]
        lines.append("  ".join(f"{name:>3}" for name in weekday_names))
        lines.append("  ".join(f"{day.day:>3}" for day in week))
        for day in week:
            events = events_by_day.get(day) or []
            if not events:
                continue
            lines.append(day.strftime("%a %b %-d"))
            for event in events:
                when = "all day" if getattr(event, "all_day", False) else event.start_clock()
                lines.append(f"  {when}  {event.title}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _paginate(text: str, lines_per_page: int) -> list[str]:
    lines = text.splitlines()
    if not lines:
        return [""]
    return [
        "\n".join(lines[i : i + lines_per_page])
        for i in range(0, len(lines), lines_per_page)
    ]
