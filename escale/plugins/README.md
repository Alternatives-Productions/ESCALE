# ESCALE plugins

A plugin adds a **page** to ESCALE — a button in the sidebar between Export
and Variables, and the screen it opens. Variables, Macro and USD Layering,
which ship with ESCALE, are plugins built exactly this way; Variables is a
complete working page, the other two are placeholders — use them as templates.

Plugins are switched on and off per user in **Settings → User → Plugins**.
Nothing is loaded for a plugin that is off.

## Where plugins live

ESCALE looks in three places, in this order. A later plugin with the same
`id` replaces an earlier one, so you can override a built-in with your own.

| Folder | What it is |
|--------|------------|
| `escale/plugins/` (inside the package) | Built-in plugins, shipped with ESCALE. |
| `~/.config/escale/plugins/` — Windows: `%APPDATA%\ESCALE\plugins\` | **Your** plugins. Created on first launch, with a copy of this README. |
| Each folder in `$ESCALE_PLUGIN_PATH` | Extra locations, separated by `:` (`;` on Windows). Handy for a studio share. |

The exact user folder is shown in Settings → Plugins (with an **Open folder** button).

## Anatomy of a plugin

One folder, two files:

```
my_plugin/
├── plugin.yaml   # the manifest — what ESCALE shows before loading anything
└── plugin.py     # the code — one function, create_page(window)
```

### plugin.yaml

```yaml
id: my_plugin              # lowercase letters, digits, underscores; must be unique
name: My plugin            # sidebar label and page title
icon: cube                 # an icon name from escale/gui/icons.py
description: One sentence shown in Settings → Plugins.
version: 0.1.0
author: Your name
order: 50                  # sidebar position among plugins (lower = higher); default 100
enabled: true              # state before the user touches the switch; default true
```

Only `id` and `name` matter; everything else has a default. Extra keys are
kept on `PluginInfo.extra` for your own use.

### plugin.py

```python
from escale.gui.plugin_page import PluginPage
from escale.gui.widgets import label


class MyPage(PluginPage):
    def build(self):
        # runs once — create widgets, add them to self.body (and self.side
        # if you asked for an inspector column)
        self.info = label("", "dim")
        self.body.addWidget(self.info)

    def refresh(self):
        # runs on every state change — read self.win, update widgets
        vm = self.win.entity
        self.info.setText(vm.full_name if vm else "Pick an asset or shot")


def create_page(window):
    return MyPage(window, "My plugin", "cube", inspector=True)
```

`create_page(window)` must return a `QWidget` with a `render()` method.
`PluginPage` gives you the house layout (path bar with breadcrumbs, body,
optional inspector) and calls `refresh()` from `render()`; you can also
return any plain `QWidget` with your own `render()` if you prefer.

### What `window` gives you

`window` is the main window. The useful bits:

- `window.pvm` — the project view-model: `.name`, `.abbr`, `.assets`,
  `.shots`, `.categories`, `.sequences`, `.project` (the core `Project`).
- `window.entity` — the selected asset/shot view-model (or `None`):
  `.full_name`, `.kind`, `.dept_order`, `.versions_for(dept, task)`, `.entity`.
- `window.user_settings` — the user's settings dict (login, dcc paths…).
- `window.toast("message")` — a transient message at the bottom.
- `window.open_path(path)` — open a file or folder in the system.
- `window.save_version()`, `window.publish()` — the shell's own actions.
- `window.save_variable(var, value, desc)`, `window.create_variable(key, value, desc, scope)`
  — persistence used by the Variables plugin (project config or user settings).

Pipeline logic belongs in `escale.core` — import it (`from escale.core import
versioning`) rather than re-implementing naming or versioning in a plugin.

## Loading and troubleshooting

- Plugins are discovered when a project opens and again when you press
  **Save changes** in Settings. Drop a new folder in, save Settings (or
  reopen the project) and it appears.
- A plugin with a broken manifest or code shows up in Settings → Plugins with
  the error in red and no switch; the rest of ESCALE is unaffected.
- Folders starting with `.` or `_` are ignored, as is any folder without a
  `plugin.yaml` or `plugin.py`.
- `python -m pytest tests/test_plugins.py` checks discovery and the switches.

## Rules of the house

- No emoji in UI text — icons come from `escale/gui/icons.py` (inline SVG).
- Style with the theme tokens (`escale.gui.theme`) and the existing widgets
  (`escale.gui.widgets`, `escale.gui.dialogs`) so the page matches the app.
- Never hardcode paths; everything project-related goes through `window.pvm`.
