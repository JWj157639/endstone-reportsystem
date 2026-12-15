"""GUI forms for the report system.

All player-facing form text is resolved through :class:`I18n`, so the same form
automatically appears in English or Chinese depending on the viewer's language.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence

from endstone import Player
from endstone.form import ActionForm, Label, ModalForm, TextInput

from .i18n import I18n

ReportSubmitCallback = Callable[[Player, str, str, str], None]


def _parse_modal_response(response: str) -> list[str]:
    """Turn the raw form response into a list of control values.

    Endstone passes the client's JSON response through as a string. Depending on
    the client it is either a list of values or an object keyed by control index.
    Being defensive here keeps the form working across Bedrock versions.
    """
    try:
        data = json.loads(response)
    except (TypeError, ValueError, json.JSONDecodeError):
        return []

    if isinstance(data, list):
        return ["" if value is None else str(value) for value in data]
    if isinstance(data, dict):

        def index_of(key: str) -> int:
            match = re.search(r"(\d+)$", key)
            return int(match.group(1)) if match else 0

        return ["" if data[key] is None else str(data[key]) for key in sorted(data, key=index_of)]
    return []


class ReportGui:
    """Builds the localized forms used by the plugin."""

    def __init__(self, i18n: I18n) -> None:
        self._i18n = i18n

    def report_form(self, player: Player, on_submit: ReportSubmitCallback) -> ModalForm:
        """Form used to file a report (target, reason, optional coordinates)."""
        tr = lambda key, **kwargs: self._i18n.tr(key, player, **kwargs)  # noqa: E731

        form = ModalForm(title=tr("gui.report.title"), submit_button=tr("gui.report.submit"))
        form.add_control(Label(tr("gui.report.content")))

        target = TextInput(label=tr("gui.report.target_label"), placeholder=tr("gui.report.target_placeholder"))
        reason = TextInput(label=tr("gui.report.reason_label"), placeholder=tr("gui.report.reason_placeholder"))
        coordinates = TextInput(label=tr("gui.report.coords_label"), placeholder=tr("gui.report.coords_placeholder"))
        form.add_control(target)
        form.add_control(reason)
        form.add_control(coordinates)

        def handle_submit(submitter: Player, response: str) -> None:
            values = _parse_modal_response(response)
            target_name = values[0] if len(values) > 0 else ""
            reason_text = values[1] if len(values) > 1 else ""
            coords_text = values[2] if len(values) > 2 else ""
            on_submit(submitter, target_name, reason_text, coords_text)

        form.on_submit = handle_submit
        return form

    def reports_form(self, player: Player, reports: Sequence[dict[str, str]]) -> ActionForm:
        """Form listing the most recent reports for staff members."""
        tr = lambda key, **kwargs: self._i18n.tr(key, player, **kwargs)  # noqa: E731

        form = ActionForm(
            title=tr("gui.reports.title"),
            content=tr("gui.reports.content", count=len(reports)),
        )
        if not reports:
            form.add_label(tr("gui.reports.empty"))
        else:
            for index, report in enumerate(reversed(list(reports)), start=1):
                form.add_label(
                    tr(
                        "gui.reports.entry",
                        index=index,
                        target=report.get("target", "?"),
                        reason=report.get("reason", ""),
                        reporter=report.get("reporter", "?"),
                        time=report.get("report_time", "?"),
                    )
                )
        form.add_button(tr("gui.reports.close"))
        return form

    def language_form(self, player: Player, on_select: Callable[[Player, str], None]) -> ActionForm:
        """Form letting a player pick English, Chinese, or follow their client."""
        tr = lambda key, **kwargs: self._i18n.tr(key, player, **kwargs)  # noqa: E731

        form = ActionForm(title=tr("gui.language.title"), content=tr("gui.language.content"))
        choices = (
            ("en_US", "gui.language.english"),
            ("zh_CN", "gui.language.chinese"),
            ("auto", "gui.language.auto"),
        )
        for locale, label_key in choices:
            form.add_button(
                tr(label_key),
                on_click=lambda submitter, selected=locale: on_select(submitter, selected),
            )
        return form
