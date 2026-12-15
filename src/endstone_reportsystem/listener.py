"""Event listeners for the report system.

Listeners are kept in a separate class so the plugin class stays focused on
lifecycle and command handling. Register it in ``on_enable`` with
``self.register_events()``.
"""

from __future__ import annotations

from endstone import ColorFormat
from endstone.event import PlayerJoinEvent, event_handler
from endstone.plugin import Plugin

from .i18n import I18n


class ReportListener:
    def __init__(self, plugin: Plugin, i18n: I18n) -> None:
        self._plugin = plugin
        self._i18n = i18n

    @event_handler
    def on_player_join(self, event: PlayerJoinEvent) -> None:
        """Remind a player about an active report cooldown when they rejoin."""
        player = event.player
        remaining = self._plugin.remaining_cooldown(player.name)  # type: ignore[attr-defined]
        if remaining > 0:
            message = self._i18n.tr("error.cooldown", player, seconds=remaining)
            player.send_message(f"{ColorFormat.RED}{message}{ColorFormat.RESET}")
