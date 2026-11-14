from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

if not __package__:
    # Run as a script: this folder is the nfsu2 package, without its __init__.
    if "nfsu2" not in sys.modules:
        _root = Path(__file__).resolve().parent
        _spec = importlib.util.spec_from_file_location("nfsu2", _root / "__init__.py",
                                                       submodule_search_locations=[str(_root)])
        sys.modules["nfsu2"] = importlib.util.module_from_spec(_spec)
    __package__ = "nfsu2"

from . import offline as off

TITLE = "NFSU2 Offline Randomizer"
PROG = "nfsu2-offline"
CONFIG_ENV = "NFSU2_OFFLINE_CONFIG"



@dataclass
class Report:
    text: str
    error: bool = False


def run_action(action: str, game_dir: Path, seed: int | None = None,
               values: dict[str, Any] | None = None) -> Report:
    try:
        if action == "restore":
            result = off.restore(Path(game_dir))
        elif action == "apply":
            result = off.apply(Path(game_dir), seed, values)
        else:
            raise ValueError(f"no action {action!r}")
    except off.OfflineRefused as error:
        off.logger.error("Offline %s refused: %s", action, error)
        return Report(f"Refused: {error}", True)
    except Exception:  # noqa: BLE001 - every failure must reach the window
        off.logger.exception("Offline %s failed.", action)
        return Report("This is a bug in the NFSU2 offline randomizer, not a "
                      "problem with your game. The game's file is replaced in "
                      "one step, so it is either the old one or the new one."
                      f"\n\n{traceback.format_exc()}", True)
    for message in result.messages:
        off.logger.info("%s", message)
    return Report("\n\n".join(result.messages), False)


def folder_report(game_dir: Path | str | None) -> Report:
    if not game_dir or not str(game_dir).strip():
        return Report("Choose your game folder (the one holding SPEED2.EXE) "
                      "with Browse..., pick a seed and options, then Apply.")
    try:
        paths = off.locate(Path(game_dir))
    except off.OfflineRefused as error:
        return Report(str(error).replace(" Nothing was written.", ""), True)
    lines = [f"Career file: {paths.target}"]
    state = off._read_state(paths)
    if state.get("seed") is not None:
        lines.append(f"Seed {state['seed']} was applied here by this tool. "
                     "Apply writes another seed over it; Restore original "
                     "puts the game's own file back.")
    elif paths.backup.exists():
        lines.append("No seed applied by this tool right now; "
                     f"{paths.backup.name} is kept from an earlier apply.")
    else:
        lines.append("No seed applied yet.")
    if (mod := off.ap_mod_installed(Path(game_dir))) is not None:
        lines.append(f"Note: the Archipelago mod is installed ({mod}). It opens "
                     "a login window when the game starts: choose 'Play "
                     "unmodified' for offline play, or remove the mod.")
    return Report("\n".join(lines))


def parse_seed(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit()):
        raise off.OfflineRefused(f"The seed {text!r} is not a whole number.")
    return int(text)


def config_path() -> Path:
    if os.environ.get(CONFIG_ENV):
        return Path(os.environ[CONFIG_ENV])
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home())
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME")
                    or Path.home() / ".config")
    return base / "nfsu2-offline" / "settings.json"


def load_settings(path: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads((path or config_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(settings: dict[str, Any], path: Path | None = None) -> str:
    path = path or config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=1) + "\n", encoding="utf-8")
    except OSError as error:
        return f"Could not remember the settings in {path}: {error}"
    return ""


def open_file(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])



@dataclass
class _Job:
    action: str
    report: Report | None = None
    thread: threading.Thread | None = None


class OfflineWindow:
    def __init__(self, root, game_dir: Path | str | None = None, *,
                 folder_editable: bool = True, remember: bool = True,
                 settings_path: Path | None = None,
                 opener: Callable[[Path], None] = open_file,
                 synchronous: bool = False) -> None:
        import tkinter
        from tkinter import ttk

        self.root = root
        self.remember = remember
        self.settings_path = settings_path
        self.opener = opener
        self.synchronous = synchronous
        self.job: _Job | None = None
        settings = load_settings(settings_path) if remember else {}
        saved = settings.get("options") if isinstance(
            settings.get("options"), dict) else {}

        root.title(TITLE)
        root.report_callback_exception = self._callback_error
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame = ttk.Frame(root, padding=10)
        frame.grid(sticky="nsew")
        frame.columnconfigure(1, weight=1)

        line = 0
        ttk.Label(frame, text="Game folder").grid(row=line, column=0, sticky="w")
        self.folder_var = tkinter.StringVar(
            value=str(game_dir or settings.get("game_folder") or ""))
        folder = ttk.Entry(frame, textvariable=self.folder_var, width=56)
        folder.grid(row=line, column=1, sticky="ew", padx=4)
        if folder_editable:
            folder.bind("<FocusOut>", lambda _e: self._folder_changed())
            folder.bind("<Return>", lambda _e: self._folder_changed())
            ttk.Button(frame, text="Browse...", command=self.browse).grid(
                row=line, column=2, sticky="ew")
        else:
            folder.state(["readonly"])
        line += 1

        ttk.Label(frame, text="Seed").grid(row=line, column=0, sticky="w",
                                           pady=(4, 0))
        self.seed_var = tkinter.StringVar(value=str(off.random_seed()))
        ttk.Entry(frame, textvariable=self.seed_var).grid(
            row=line, column=1, sticky="ew", padx=4, pady=(4, 0))
        ttk.Button(frame, text="New seed", command=self.new_seed).grid(
            row=line, column=2, sticky="ew", pady=(4, 0))
        line += 1

        self.variables: dict[str, Any] = {}
        for group, specs in off.grouped_specs():
            box = ttk.LabelFrame(frame, text=group, padding=(8, 2))
            box.grid(row=line, column=0, columnspan=3, sticky="ew", pady=(6, 0))
            box.columnconfigure(2, weight=1)
            for row, spec in enumerate(specs):
                ttk.Label(box, text=spec.name, width=24).grid(
                    row=row, column=0, sticky="w", padx=(0, 8))
                value = str(saved.get(spec.name, spec.default_text()))
                try:
                    spec.parse(value)
                except off.OfflineRefused:
                    value = spec.default_text()
                var = tkinter.StringVar(value=value)
                if spec.menu():
                    ttk.Combobox(box, textvariable=var, values=spec.menu(),
                                 state="readonly", width=18).grid(
                        row=row, column=1, sticky="w")
                else:
                    ttk.Entry(box, textvariable=var, width=20).grid(
                        row=row, column=1, sticky="w")
                    ttk.Label(box, text=spec.describe()).grid(
                        row=row, column=2, sticky="w", padx=6)
                self.variables[spec.name] = var
            line += 1

        bar = ttk.Frame(frame)
        bar.grid(row=line, column=0, columnspan=3, sticky="w", pady=(10, 6))
        self.buttons = []
        for label, command in (("Apply", self.apply),
                               ("Restore original", self.restore),
                               ("Open spoiler", self.open_spoiler),
                               ("Close", self.close)):
            button = ttk.Button(bar, text=label, command=command)
            button.pack(side="left", padx=(0, 6))
            self.buttons.append(button)
        line += 1

        frame.rowconfigure(line, weight=1)
        status = ttk.Frame(frame)
        status.grid(row=line, column=0, columnspan=3, sticky="nsew")
        status.columnconfigure(0, weight=1)
        status.rowconfigure(0, weight=1)
        self.status = tkinter.Text(status, height=10, width=80, wrap="word",
                                   state="disabled", relief="sunken")
        self.status.tag_configure("error", foreground="#b00020")
        scroll = ttk.Scrollbar(status, command=self.status.yview)
        self.status.configure(yscrollcommand=scroll.set)
        self.status.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        self.show(folder_report(self.folder_var.get()))

    # -- the status pane --
    def show(self, report: Report) -> None:
        self.status.configure(state="normal")
        self.status.delete("1.0", "end")
        self.status.insert("end", report.text, ("error",) if report.error else ())
        self.status.configure(state="disabled")
        self.last = report

    def status_text(self) -> str:
        return self.status.get("1.0", "end").rstrip("\n")

    def _callback_error(self, kind, value, trace) -> None:
        text = "".join(traceback.format_exception(kind, value, trace))
        off.logger.error("Window callback failed:\n%s", text)
        self._busy(False)
        self.show(Report("This is a bug in the NFSU2 offline randomizer.\n\n"
                         + text, True))

    # -- the buttons --
    def new_seed(self) -> None:
        self.seed_var.set(str(off.random_seed()))

    def browse(self) -> None:
        from tkinter import filedialog
        chosen = filedialog.askdirectory(
            parent=self.root, title="The Need for Speed Underground 2 folder "
            "(the one holding SPEED2.EXE)",
            initialdir=self.folder_var.get() or None, mustexist=True)
        if chosen:
            self.folder_var.set(str(Path(chosen)))
            self._folder_changed()

    def _folder_changed(self) -> None:
        if self.job is None:
            self.show(folder_report(self.folder_var.get()))
            self._remember()

    def values(self) -> dict[str, str]:
        return {name: var.get() for name, var in self.variables.items()}

    def apply(self) -> None:
        self._start("apply")

    def restore(self) -> None:
        self._start("restore")

    def open_spoiler(self) -> None:
        try:
            spoiler = off.locate(self._folder()).spoiler
        except off.OfflineRefused as error:
            self.show(Report(f"Refused: {error}", True))
            return
        if not spoiler.is_file():
            self.show(Report(f"There is no spoiler log yet ({spoiler}). "
                             "Apply a seed first.", True))
            return
        try:
            self.opener(spoiler)
        except Exception as error:  # noqa: BLE001 - say so in the window
            self.show(Report(f"Could not open {spoiler}: {error}", True))

    def close(self) -> None:
        if self.job is not None:
            self.show(Report("Still working - close the window once this "
                             "has finished.", True))
            return
        self._remember()
        self.root.destroy()

    # -- the work --
    def _folder(self) -> Path:
        text = self.folder_var.get().strip()
        if not text:
            raise off.OfflineRefused("Choose the game folder first (the one "
                                     "holding SPEED2.EXE).")
        return Path(text)

    def _busy(self, busy: bool) -> None:
        for button in self.buttons[:3]:
            button.state(["disabled"] if busy else ["!disabled"])
        self.root.configure(cursor="watch" if busy else "")

    def _start(self, action: str) -> None:
        if self.job is not None:
            return
        try:
            game_dir = self._folder()
            seed = None
            if action == "apply":
                seed = parse_seed(self.seed_var.get())
                if seed is None:
                    seed = off.random_seed()
                    self.seed_var.set(str(seed))
        except off.OfflineRefused as error:
            self.show(Report(f"Refused: {error}", True))
            return
        values = self.values()
        self.job = _Job(action)
        self._busy(True)
        self.show(Report("Applying seed " + str(seed) + "..." if action == "apply"
                         else "Restoring the original..."))

        def work() -> None:
            self.job.report = run_action(action, game_dir, seed, values)

        if self.synchronous:
            work()
            self._finish()
            return
        self.job.thread = threading.Thread(target=work, daemon=True)
        self.job.thread.start()
        self.root.after(50, self._poll)

    def _poll(self) -> None:
        if self.job is not None and self.job.report is None:
            self.root.after(50, self._poll)
            return
        self._finish()

    def _finish(self) -> None:
        job, self.job = self.job, None
        self._busy(False)
        if job is None or job.report is None:
            return
        report = job.report
        if not report.error:
            note = self._remember()
            if note:
                report = Report(report.text + "\n\n" + note, False)
        self.show(report)

    def _remember(self) -> str:
        if not self.remember:
            return ""
        return save_settings({"game_folder": self.folder_var.get().strip(),
                              "options": self.values()}, self.settings_path)


def run_window(game_dir: Path | str | None = None, *,
               folder_editable: bool = True, remember: bool = True) -> None:
    import tkinter

    _dpi_aware()
    root = tkinter.Tk()
    OfflineWindow(root, game_dir, folder_editable=folder_editable,
                  remember=remember)
    root.mainloop()



def _dpi_aware() -> None:
    if os.name == "nt":
        with contextlib.suppress(Exception):
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)


def _hide_own_console() -> None:
    if os.name != "nt":
        return
    with contextlib.suppress(Exception):
        import ctypes
        kernel32 = ctypes.windll.kernel32
        processes = (ctypes.c_uint * 4)()
        if kernel32.GetConsoleProcessList(processes, 4) == 1:
            ctypes.windll.user32.ShowWindow(kernel32.GetConsoleWindow(), 0)


# A --windowed exe has no stdout: given arguments, it prints into the console of the terminal that started it.
def _attach_console() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        if not ctypes.windll.kernel32.AttachConsole(-1):     # ATTACH_PARENT_PROCESS
            return False
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        sys.stderr = sys.stdout
        print()             # the prompt is already on this line
        return True
    except Exception:  # noqa: BLE001 - fall back to a message box
        return False


def gui() -> int:
    try:
        import tkinter
    except ImportError:
        print("This Python has no tkinter, so the window cannot open. Use the "
              f"command line instead: {PROG} --help", file=sys.stderr)
        return 1
    _hide_own_console()
    try:
        run_window()
    except tkinter.TclError as error:
        print(f"The window could not open ({error}). Use the command line "
              f"instead: {PROG} --help", file=sys.stderr)
        return 1
    return 0


def cli(argv: list[str]) -> int:
    if sys.stdout is not None or _attach_console():
        try:
            return off.main(argv, prog=PROG)
        except SystemExit as stop:          # argparse: --help, a bad flag
            return stop.code if isinstance(stop.code, int) else 1
    # A windowed exe with no terminal: collect the output and show it.
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
        try:
            code = off.main(argv, out=lambda text: print(text), prog=PROG)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
    if os.environ.get("CI"):        # never a dialog nobody can click
        return code
    with contextlib.suppress(Exception):
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        (messagebox.showerror if code else messagebox.showinfo)(
            TITLE, buffer.getvalue() or f"exit code {code}")
        root.destroy()
    return code


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return gui()
    if argv[0] == "--cli":
        argv = argv[1:]
    return cli(argv)


if __name__ == "__main__":
    raise SystemExit(main())
