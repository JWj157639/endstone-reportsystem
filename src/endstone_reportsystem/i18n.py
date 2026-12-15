"""Bilingual (English / Chinese) text lookup for the report system.

Translation files live in ``lang/`` next to this module. They are copied into the
plugin's data folder on first run (see ``ReportSystemPlugin.on_enable``), so server
admins can edit them without touching the packaged defaults. The packaged files
are used as a fallback if the editable copies are missing or invalid.
"""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_LOCALE = "en_US"
SUPPORTED_LOCALES = ("en_US", "zh_CN")


def normalize_locale(locale: str | None) -> str:
    """Map a Minecraft/BCP-47 locale string to one of our supported locales."""
    if not locale:
        return DEFAULT_LOCALE
    normalized = locale.strip().replace("-", "_").lower()
    if normalized.startswith("zh"):
        return "zh_CN"
    return DEFAULT_LOCALE


def _read_language_file(path: Path) -> dict[str, str]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            data = json.load(stream)
        if isinstance(data, dict):
            return {str(key): str(value) for key, value in data.items()}
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return {}


class I18n:
    """Loads language files and resolves text for a given player or locale.

    Resolution order for a key:
    1. editable language file in the plugin data folder
    2. packaged language file inside the wheel
    3. the English value
    4. the key itself (so a missing translation is obvious but never crashes)
    """

    def __init__(self, default_locale: str = "auto", data_folder: Path | None = None) -> None:
        self._default_locale = default_locale or "auto"
        self._data_folder = data_folder
        self._packaged_folder = Path(__file__).parent / "lang"
        self._player_locales: dict[str, str] = {}
        self._translations: dict[str, dict[str, str]] = {}
        self.reload()

    @property
    def default_locale(self) -> str:
        return self._default_locale

    def reload(self) -> None:
        """Re-read all language files. Call this after an admin edits them."""
        english = self._load(DEFAULT_LOCALE)
        self._translations[DEFAULT_LOCALE] = english
        for locale in SUPPORTED_LOCALES:
            if locale == DEFAULT_LOCALE:
                continue
            merged = dict(english)
            merged.update(self._load(locale))
            self._translations[locale] = merged

    def _load(self, locale: str) -> dict[str, str]:
        # Prefer the admin-editable copy in the data folder, then the packaged one.
        paths = []
        if self._data_folder is not None:
            paths.append(self._data_folder / f"{locale}.json")
        paths.append(self._packaged_folder / f"{locale}.json")
        for path in paths:
            data = _read_language_file(path)
            if data:
                return data
        return {}

    def locale_for(self, player=None) -> str:
        """Resolve the locale for a player (or for the server when player is None)."""
        if player is not None:
            override = self._player_locales.get(player.name)
            if override is not None:
                return override

        configured = self._default_locale.strip().lower()
        if configured and configured != "auto":
            return normalize_locale(configured)

        if player is not None:
            return normalize_locale(getattr(player, "locale", None))
        return DEFAULT_LOCALE

    def set_player_locale(self, player, locale: str) -> None:
        """Persist a per-player language choice for this server session."""
        if normalize_locale(locale) == DEFAULT_LOCALE and locale.strip().lower() in ("auto", "default", ""):
            self._player_locales.pop(player.name, None)
        else:
            self._player_locales[player.name] = normalize_locale(locale)

    def tr(self, key: str, player=None, **kwargs: object) -> str:
        """Translate ``key``, with ``{placeholder}`` substitution."""
        locale = self.locale_for(player)
        text = self._translations.get(locale, {}).get(key)
        if text is None:
            text = self._translations.get(DEFAULT_LOCALE, {}).get(key, key)
        if kwargs:
            try:
                text = text.format(**kwargs)
            except (KeyError, ValueError, IndexError):
                pass
        return text
