# Endstone ReportSystem

A player report system for [Endstone](https://endstone.dev/latest/) servers, built on the official
Python plugin template. It supports command-line and GUI reporting, per-player cooldowns, staff chat
alerts, CSV history, and bilingual English / Chinese messages and forms.

**中文使用教程（玩家 + 腐竹）：[docs/使用教程.md](docs/使用教程.md)**

## Commands

| Command | Permission | Description |
|---------|------------|-------------|
| `/report` | `reportsystem.use` (everyone) | Opens a GUI form to file a report |
| `/report <target> [reason] [coordinates]` | `reportsystem.use` (everyone) | Quick report from chat; coordinates default to your current position |
| `/reports` | `reportsystem.staff` (op) | Opens a GUI listing the most recent reports |
| `/reportlang` | `reportsystem.lang` (everyone) | Opens a GUI to pick English, 简体中文, or follow your client locale |

## Language (lang / GUI)

Language files live in `src/endstone_reportsystem/lang/`:

- `en_US.json`
- `zh_CN.json`

They are copied to `plugins/reportsystem/lang/` on first run, so administrators can edit translations
without rebuilding the plugin. Every chat message, staff alert, and form label/button is resolved
through the language files.

Set `language` in `config.toml`:

- `"auto"` — follow each player's client locale (Chinese clients get Chinese, others get English)
- `"zh_CN"` or `"en_US"` — force one language for everyone

Players can override the server default for their own session with `/reportlang`.

## Configuration

`config.toml` (copied to `plugins/reportsystem/config.toml` on first run):

```toml
language = "auto"
history_limit = 10

[commands]
report = true
reports = true
reportlang = true

staff_notifications = true
cooldown = 60
data_file = "reports.csv"
```

Reports are stored as CSV with the columns `report_time, reporter, target, reason, coordinates,
reporter_location`, so existing `reports.csv` files from the old plugin remain compatible.

## Project structure

```
src/endstone_reportsystem/
  __init__.py       Re-exports the plugin class
  plugin.py         Lifecycle, commands, report storage and staff alerts
  listener.py       Player-join cooldown reminder
  gui.py            Localized ModalForm / ActionForm definitions
  i18n.py           Language-file loader and locale resolution
  config.toml       Default config (copied on first run)
  lang/             en_US.json and zh_CN.json
```

Entry point: `reportsystem = "endstone_reportsystem:ReportSystemPlugin"`, targeting API `0.11`.

## Development

```bash
uv sync --extra dev
uv run ruff check src/
uv build
```

Copy the `.whl` from `dist/` into your server's `plugins/` folder and restart. For live development,
install in editable mode (`pip install -e .`) and use `/reload` in-game.
