"""Player report system with localized messages and GUI forms.

This is the report-system plugin ported to the official Endstone template:
commands and permissions are declared as class attributes, configuration is read
through ``self.config``, and event handling lives in a separate listener class.
"""

from __future__ import annotations

import csv
import math
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from endstone import ColorFormat, Player
from endstone.command import Command, CommandSender
from endstone.plugin import Plugin
from typing_extensions import override

from .gui import ReportGui
from .i18n import SUPPORTED_LOCALES, I18n
from .listener import ReportListener

REPORT_USAGE = "/report <target> [reason] [coordinates]"


class ReportSystemPlugin(Plugin):
    """Report players for rule breaking, with cooldowns, staff alerts and GUIs."""

    # Prefix shown in log messages, e.g. [ReportSystem] Enabled!
    prefix = "ReportSystem"

    # Must match the major.minor version of the Endstone API you are targeting.
    api_version = "0.11"

    # Kept identical to the original plugin so existing reports.csv files work.
    REPORT_FIELDS = ["report_time", "reporter", "target", "reason", "coordinates", "reporter_location"]

    commands = {
        "report": {
            "description": "Report a rule-breaking player (opens a form)",
            "usages": ["/report", REPORT_USAGE],
            "permissions": ["reportsystem.use"],
        },
        "reports": {
            "description": "View recent reports (staff only)",
            "usages": ["/reports"],
            "permissions": ["reportsystem.staff"],
        },
        "reportlang": {
            "description": "Choose the language used by ReportSystem",
            "usages": ["/reportlang"],
            "permissions": ["reportsystem.lang"],
        },
    }

    permissions = {
        "reportsystem.use": {
            "description": "Allow using the /report command.",
            "default": True,
        },
        "reportsystem.staff": {
            "description": "Receive report notifications and view /reports.",
            "default": "op",
        },
        "reportsystem.lang": {
            "description": "Allow changing your ReportSystem language.",
            "default": True,
        },
    }

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    @override
    def on_load(self) -> None:
        self._cooldowns: dict[str, float] = {}
        self._reports: list[dict[str, str]] = []
        self._data_lock = threading.Lock()
        self._data_path: Path | None = None
        self._i18n: I18n | None = None
        self._gui: ReportGui | None = None

    @override
    def on_enable(self) -> None:
        # Copies config.toml to the data folder on first run, preserving edits.
        self.save_default_config()
        self.logger.info(self._tr("log.config_loaded", path=Path(self.data_folder) / "config.toml"))

        # Ship the language files as editable resources in the data folder.
        for locale in SUPPORTED_LOCALES:
            try:
                self.save_resources(f"lang/{locale}.json")
            except (OSError, FileNotFoundError) as error:
                self.logger.warning(f"Could not copy language file {locale}: {error}")

        self._i18n = I18n(self.config.get("language", "auto"), Path(self.data_folder) / "lang")
        self._gui = ReportGui(self._i18n)

        self._init_report_file()
        self._load_reports()

        self.register_events(ReportListener(self, self._i18n))

        command = self.get_command("report")
        if command:
            self.logger.info(self._tr("log.command_registered", name="report"))
        else:
            self.logger.error(self._tr("log.command_missing", name="report"))

        self.logger.info(self._tr("plugin.enabled"))

    @override
    def on_disable(self) -> None:
        self._save_reports()
        self.logger.info(self._tr("plugin.disabled"))

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    @override
    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        if not self._is_command_enabled(command.name):
            sender.send_error_message(self._tr("error.command_disabled", sender))
            return True

        match command.name:
            case "report":
                self._handle_report(sender, args)
            case "reports":
                self._handle_reports(sender)
            case "reportlang":
                self._handle_language(sender)
            case _:
                sender.send_error_message(f"Unhandled command /{command.name} {' '.join(args)}")
        return True

    def _handle_report(self, sender: CommandSender, args: list[str]) -> None:
        if not isinstance(sender, Player):
            sender.send_message(f"{ColorFormat.RED}{self._tr('error.console_only', sender)}{ColorFormat.RESET}")
            return
        if not sender.has_permission("reportsystem.use"):
            sender.send_message(f"{ColorFormat.RED}{self._tr('error.no_permission', sender)}{ColorFormat.RESET}")
            return

        if not args:
            # No arguments: open the localized GUI form.
            assert self._gui is not None
            sender.send_form(self._gui.report_form(sender, self._submit_report))
            return

        target = args[0].strip()
        reason = args[1].strip() if len(args) >= 2 else self._tr("report.no_reason", sender)
        coordinates = " ".join(args[2:]).strip() if len(args) >= 3 else ""
        self._submit_report(sender, target, reason, coordinates)

    def _submit_report(self, reporter: Player, target: str, reason: str, coordinates: str) -> None:
        try:
            target = target.strip()
            if not target:
                message = self._tr("error.target_required", reporter)
                reporter.send_message(f"{ColorFormat.RED}{message}{ColorFormat.RESET}")
                return

            reason = reason.strip() or self._tr("report.no_reason", reporter)
            if not coordinates.strip():
                coordinates = self._get_player_location(reporter)

            remaining = self.remaining_cooldown(reporter.name)
            if remaining > 0:
                reporter.send_message(
                    f"{ColorFormat.RED}{self._tr('error.cooldown', reporter, seconds=remaining)}{ColorFormat.RESET}"
                )
                return

            record = {
                "report_time": datetime.now().isoformat(timespec="seconds"),
                "reporter": reporter.name,
                "target": target,
                "reason": reason,
                "coordinates": coordinates,
                "reporter_location": self._get_player_location(reporter),
            }
            self._reports.append(record)
            self._cooldowns[reporter.name] = time.time() + float(self.config.get("cooldown", 60))

            # Schedule the disk write so the server thread is never blocked.
            self.server.scheduler.run_task(self, lambda: self._write_report(record), delay=1)

            self._notify_staff(reporter.name, target, reason, coordinates)
            reporter.send_message(f"{ColorFormat.GREEN}{self._tr('report.success', reporter)}{ColorFormat.RESET}")
        except Exception:  # pragma: no cover - defensive guard around user input
            reporter.send_message(f"{ColorFormat.RED}{self._tr('error.report_failed', reporter)}{ColorFormat.RESET}")
            self.logger.error(f"Report processing error:\n{traceback.format_exc()}")

    def _handle_reports(self, sender: CommandSender) -> None:
        limit = max(1, int(self.config.get("history_limit", 10)))
        reports = self._reports[-limit:]
        if isinstance(sender, Player):
            assert self._gui is not None
            sender.send_form(self._gui.reports_form(sender, reports))
            return

        if not reports:
            self.logger.info(self._tr("gui.reports.empty"))
            return
        for index, report in enumerate(reversed(reports), start=1):
            self.logger.info(
                self._tr(
                    "gui.reports.entry",
                    index=index,
                    target=report.get("target", "?"),
                    reason=report.get("reason", ""),
                    reporter=report.get("reporter", "?"),
                    time=report.get("report_time", "?"),
                )
            )

    def _handle_language(self, sender: CommandSender) -> None:
        if not isinstance(sender, Player):
            sender.send_message(f"{ColorFormat.RED}{self._tr('error.console_only', sender)}{ColorFormat.RESET}")
            return
        assert self._gui is not None
        sender.send_form(self._gui.language_form(sender, self._on_language_selected))

    def _on_language_selected(self, player: Player, locale: str) -> None:
        assert self._i18n is not None
        self._i18n.set_player_locale(player, locale)
        label_key = {
            "en_US": "gui.language.english",
            "zh_CN": "gui.language.chinese",
            "auto": "gui.language.auto",
        }.get(locale, "gui.language.auto")
        language = self._i18n.tr(label_key, player)
        message = self._i18n.tr("gui.language.set", player, language=language)
        player.send_message(f"{ColorFormat.GREEN}{message}{ColorFormat.RESET}")

    # ------------------------------------------------------------------
    # Storage
    # ------------------------------------------------------------------
    def _init_report_file(self) -> None:
        data_file = str(self.config.get("data_file", "reports.csv"))
        self._data_path = Path(self.data_folder) / data_file
        self._data_path.parent.mkdir(parents=True, exist_ok=True)
        self.logger.info(self._tr("log.report_file", path=self._data_path.resolve()))

        if not self._data_path.exists():
            with self._data_lock, self._data_path.open("w", newline="", encoding="utf-8") as stream:
                csv.DictWriter(stream, fieldnames=self.REPORT_FIELDS).writeheader()

    def _load_reports(self) -> None:
        if self._data_path is None or not self._data_path.exists():
            return
        try:
            with self._data_lock, self._data_path.open("r", encoding="utf-8") as stream:
                self._reports = [dict(row) for row in csv.DictReader(stream)]
            self.logger.info(self._tr("log.reports_loaded", count=len(self._reports)))
        except (OSError, csv.Error) as error:
            self.logger.error(f"Failed to load reports: {error}")
            self._reports = []

    def _write_report(self, record: dict[str, str]) -> None:
        if self._data_path is None:
            return
        try:
            with self._data_lock, self._data_path.open("a", newline="", encoding="utf-8") as stream:
                csv.DictWriter(stream, fieldnames=self.REPORT_FIELDS).writerow(record)
            self.logger.info(self._tr("log.async_saved", reporter=record.get("reporter", "?")))
        except (OSError, csv.Error) as error:
            self.logger.error(f"Failed to save report: {error}")

    def _save_reports(self) -> None:
        if self._data_path is None:
            return
        try:
            with self._data_lock, self._data_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=self.REPORT_FIELDS)
                writer.writeheader()
                writer.writerows(self._reports)
            self.logger.info(self._tr("log.reports_saved", count=len(self._reports)))
        except (OSError, csv.Error) as error:
            self.logger.error(f"Failed to save reports: {error}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _tr(self, key: str, sender: CommandSender | None = None, **kwargs: object) -> str:
        """Translate a key for the given sender (or the configured server locale)."""
        assert self._i18n is not None
        player = sender if isinstance(sender, Player) else None
        return self._i18n.tr(key, player, **kwargs)

    def _is_command_enabled(self, name: str) -> bool:
        commands = self.config.get("commands", {})
        return bool(commands.get(name, True))

    def remaining_cooldown(self, player_name: str) -> int:
        """Seconds left before ``player_name`` may submit another report."""
        expires_at = self._cooldowns.get(player_name, 0.0)
        return max(0, math.ceil(expires_at - time.time()))

    def _get_player_location(self, player_name: str) -> str:
        player = self.server.get_player(player_name)
        if player is None:
            return "Unknown"
        location = player.location
        return f"({location.x:.0f}, {location.y:.0f}, {location.z:.0f})"

    def _notify_staff(self, reporter_name: str, target: str, reason: str, coordinates: str) -> None:
        if not bool(self.config.get("staff_notifications", True)):
            return
        staff_list = [p for p in self.server.online_players if p.has_permission("reportsystem.staff")]
        if not staff_list:
            self.logger.info(self._tr("log.no_staff"))
            return

        # Build the alert per staff member so each one sees their own language.
        now = datetime.now().strftime("%H:%M:%S")
        for staff in staff_list:
            tr = lambda key, **kwargs: self._i18n.tr(key, staff, **kwargs)  # noqa: E731
            lines = [
                f"{ColorFormat.YELLOW}{tr('staff.alert.title')}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.target')}: {ColorFormat.RED}{target}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.reporter')}: "
                f"{ColorFormat.GREEN}{reporter_name}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.reason')}: {ColorFormat.WHITE}{reason}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.coordinates')}: "
                f"{ColorFormat.BLUE}{coordinates}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.location')}: "
                f"{ColorFormat.BLUE}{self._get_player_location(reporter_name)}{ColorFormat.RESET}",
                f"{ColorFormat.GRAY}{tr('staff.alert.time')}: {ColorFormat.WHITE}{now}{ColorFormat.RESET}",
            ]
            staff.send_message("\n".join(lines))
