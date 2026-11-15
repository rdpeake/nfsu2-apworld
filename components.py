from __future__ import annotations

from pathlib import Path
from typing import Callable

import settings
from worlds.LauncherComponents import (Component, SuffixIdentifier, Type,
                                       components)

from .ids import GAME


class NFSU2Settings(settings.Group):
    class GameFolder(settings.UserFolderPath):
        """The folder containing SPEED2.EXE."""

        description = "Need for Speed Underground 2 install folder"

    # Required: the first run opens a folder browser; headless, resolving it raises.
    game_folder: GameFolder = GameFolder(
        "C:/Program Files (x86)/EA GAMES/Need for Speed Underground 2")


def _game_folder() -> Path | None:
    from Utils import messagebox

    from .installer import logger

    # The Launcher shows no exception from these entries: every failure must reach a messagebox.
    try:
        from . import NFSU2World
        folder = NFSU2World.settings.game_folder
    except FileNotFoundError as error:
        logger.error("Game folder not resolved: %s", error)
        messagebox("NFSU2 install not found", f"{error}\n\nSet `nfsu2_options: "
                   "game_folder:` in host.yaml and run this again.", error=True)
        return None
    except Exception as error:  # noqa: BLE001
        logger.exception("Game folder not resolved.")
        messagebox("NFSU2 install not found",
                   f"Could not work out where the game is installed.\n\n"
                   f"{type(error).__name__}: {error}\n\n"
                   "Set `nfsu2_options: game_folder:` in host.yaml to the folder "
                   "holding SPEED2.EXE and run this again.", error=True)
        return None
    return Path(str(folder))


def run(*args: str) -> None:
    from Utils import messagebox

    from .installer import InstallRefused, install, launch_game, logger

    patches = [Path(a) for a in args if a.lower().endswith(".apnfsu2")]

    if (game_dir := _game_folder()) is None:
        return

    try:
        problems = install(game_dir, patches[0] if patches else None)
    except InstallRefused as error:
        logger.error("Setup refused: %s", error)
        messagebox("NFSU2 setup refused", str(error), error=True)
        return
    except Exception:  # noqa: BLE001
        import traceback
        logger.exception("Setup failed.")
        messagebox("NFSU2 setup failed",
                   f"This is a bug in the NFSU2 world, not a problem with your "
                   f"install, and it may have stopped part way.\n\n"
                   f"{traceback.format_exc()}", error=True)
        return

    if problems:
        messagebox("NFSU2 setup", "\n\n".join(
            [*problems, "The game was not started."]), error=True)
        return
    if not patches:
        messagebox("NFSU2 setup", "The game-side mod is set up. Open your "
                   ".apnfsu2 patch to start a seed.")
        return

    logger.info("Starting %s.", game_dir)
    try:
        launch_game(game_dir)
    except InstallRefused as error:
        logger.error("Launch failed: %s", error)
        messagebox("NFSU2 setup", str(error), error=True)


# Run in the Launcher's process: a messagebox from a spawned subprocess finds no GUI.
# Type.CLIENT: the Launcher's Open Patch lists only CLIENT suffixes, and an apworld's suffix has no file association.
components.append(Component(
    "Need for Speed Underground 2 Setup",
    game_name=GAME,
    component_type=Type.CLIENT,
    func=run,
    file_identifier=SuffixIdentifier(".apnfsu2"),
    description="Install the game-side mod and write this seed's settings."))


# Kivy inside the Launcher: a second toolkit's dialog in its process can hang it.
def _confirm(title: str, text: str, on_yes: Callable[[], None]) -> None:
    from Utils import is_kivy_running

    if is_kivy_running():
        from kvui import ButtonsPrompt

        def answer(button: str) -> None:
            prompt.dismiss()
            if button == "Delete":
                on_yes()

        prompt = ButtonsPrompt(title, text, answer, "Delete", "Cancel")
        prompt.open()
        return

    import tkinter
    from tkinter.messagebox import askyesno
    root = tkinter.Tk()
    root.withdraw()
    try:
        yes = askyesno(title, text, icon="warning", default="no")
    finally:
        root.destroy()
    if yes:
        on_yes()


def clean_up(*args: str) -> None:
    from Utils import messagebox

    from .cleanup import _size, describe, megabytes, remove, survey
    from .installer import BUNDLE_DIR, resolve_child, logger

    if (game_dir := _game_folder()) is None:
        return
    if resolve_child(game_dir, BUNDLE_DIR) is None:
        messagebox("NFSU2 clean up", f"No {BUNDLE_DIR} folder in {game_dir}, so this "
                   "is not a game install. Nothing was removed.", error=True)
        return

    try:
        seeds = survey(game_dir)
    except Exception:  # noqa: BLE001 - the player must see a failure
        import traceback
        logger.exception("Survey of old seeds failed.")
        messagebox("NFSU2 clean up failed", f"Nothing was removed.\n\n"
                   f"{traceback.format_exc()}", error=True)
        return

    for seed in seeds:
        logger.info("Seed %s: %s%s", seed.hash, ", ".join(
            f"{f.name} ({megabytes(_size(f))})" for f in seed.files),
            f"; protected by {', '.join(str(s) for s in seed.saves)}"
            if seed.saves else "")
    doomed = [s for s in seeds if not s.saves]
    if not doomed:
        kept = len(seeds)
        messagebox("NFSU2 clean up", "Nothing to remove." + (
            f" The {kept} seed(s) in GLOBAL each have a save folder, so their "
            "files are kept." if kept else " No earlier seed has files in "
            "GLOBAL."))
        return

    def delete() -> None:
        removed, failed = remove(doomed)
        logger.info("Removed %d file(s) from %d seed(s).", len(removed),
                    len(doomed))
        text = f"Removed {len(removed)} file(s)."
        if failed:
            text += "\n\nCould not remove:\n" + "\n".join(failed)
        messagebox("NFSU2 clean up", text, error=bool(failed))

    _confirm("NFSU2: clean up old seeds", describe(seeds), delete)


components.append(Component(
    "NFSU2 Clean Up Old Seeds",
    game_name=GAME,
    component_type=Type.TOOL,
    func=clean_up,
    description="Remove earlier seeds' files from the game's GLOBAL folder, "
                "keeping every seed that has a save folder."))


def _offline_kivy(game_dir: Path) -> None:
    import threading

    from kivy.clock import Clock
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.gridlayout import GridLayout
    from kivy.uix.label import Label
    from kivy.uix.popup import Popup
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.spinner import Spinner
    from kivy.uix.textinput import TextInput
    from Utils import messagebox

    from .offline import grouped_specs, random_seed
    from .offline_ui import run_action

    row = dict(size_hint_y=None, height=dp(36))
    grid = GridLayout(cols=2, spacing=dp(4), size_hint_y=None)
    grid.bind(minimum_height=grid.setter("height"))
    grid.add_widget(Label(text="seed", **row))
    seed_box = BoxLayout(spacing=dp(4), **row)
    seed_input = TextInput(text=str(random_seed()), multiline=False,
                           input_filter="int")
    new_seed = Button(text="New", size_hint_x=0.3)
    new_seed.bind(on_release=lambda *_: setattr(seed_input, "text",
                                                str(random_seed())))
    seed_box.add_widget(seed_input)
    seed_box.add_widget(new_seed)
    grid.add_widget(seed_box)

    widgets = {}

    def add_option(spec) -> None:
        grid.add_widget(Label(text=spec.name, **row))
        if spec.menu():
            widget = Spinner(text=spec.default_text(), values=spec.menu(), **row)
        else:
            widget = TextInput(text=spec.default_text(), multiline=False,
                               input_filter="int", **row)
        widgets[spec.name] = widget
        grid.add_widget(widget)

    for group, specs in grouped_specs():
        grid.add_widget(Label(text=f"[b]{group}[/b]", markup=True, **row))
        grid.add_widget(Label(text="", **row))
        for spec in specs:
            add_option(spec)

    scroll = ScrollView()
    scroll.add_widget(grid)
    body = BoxLayout(orientation="vertical", spacing=dp(6))
    body.add_widget(Label(text=f"Game folder: {game_dir}", size_hint_y=None,
                          height=dp(30)))
    body.add_widget(scroll)
    buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
    body.add_widget(buttons)
    popup = Popup(title="NFSU2 Offline Randomizer", content=body,
                  size_hint=(0.9, 0.9), auto_dismiss=False)

    def run(action: str) -> None:
        values = {name: w.text for name, w in widgets.items()}
        try:
            seed = int(seed_input.text) if seed_input.text.strip() else None
        except ValueError:
            seed = None
        for button in buttons.children:
            button.disabled = True

        def work() -> None:
            report = run_action(action, game_dir, seed, values)
            bug = report.error and report.text.startswith("This is a bug")
            title = "NFSU2 offline randomiser failed" if bug else "NFSU2 offline randomiser"

            def done(_dt) -> None:
                for button in buttons.children:
                    button.disabled = False
                messagebox(title, report.text, error=report.error)
            Clock.schedule_once(done)
        threading.Thread(target=work, daemon=True).start()

    for label, action in (("Apply", "apply"), ("Restore original", "restore"),
                          ("Close", None)):
        button = Button(text=label)
        if action is None:
            button.bind(on_release=lambda *_: popup.dismiss())
        else:
            button.bind(on_release=lambda *_, a=action: run(a))
        buttons.add_widget(button)
    popup.open()


def offline(*args: str) -> None:
    from Utils import is_kivy_running

    from .installer import logger
    from .offline import main

    if args:
        def out(text: str) -> None:
            print(text)
            logger.info("%s", text)
        main(list(args), out=out)
        return
    if (game_dir := _game_folder()) is None:
        return
    if is_kivy_running():
        _offline_kivy(game_dir)
    else:
        from .offline_ui import run_window
        run_window(game_dir, folder_editable=False, remember=False)


components.append(Component(
    "NFSU2 Offline Randomizer",
    game_name=GAME,
    component_type=Type.TOOL,
    func=offline,
    description="Randomise the career in your own game files, without an "
                "Archipelago server or the client mod. Restores the "
                "original on request."))
