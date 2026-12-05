"""The Textual front end: an amber-on-black terminal.

All of the game happens in engine.Game. This module only shows its output
and passes typed commands back to it.
"""

from __future__ import annotations

from rich.align import Align
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.theme import Theme
from textual.widgets import Input, RichLog, Static

from .engine import Game, Line

AMBER = "#FFB000"
BRIGHT = "#FFCC4D"
DIM = "#B87A00"
FAINT = "#5A3C00"
BLACK = "#000000"

COPYRIGHT = "© 2026 Tiny Moosh Games Inc."

LINE_STYLES = {
    "room": Style(color=BRIGHT, bold=True, underline=True),
    "text": Style(color=AMBER),
    "note": Style(color=DIM),
    "error": Style(color=DIM, italic=True),
    "echo": Style(color=BRIGHT, bold=True),
}
BANNER_STYLE = Style(color=BLACK, bgcolor=AMBER, bold=True)

THEME = Theme(
    name="lantern-amber",
    primary=AMBER,
    secondary=DIM,
    accent=BRIGHT,
    foreground=AMBER,
    background=BLACK,
    surface=BLACK,
    panel=BLACK,
    warning=AMBER,
    error=AMBER,
    success=AMBER,
    dark=True,
    variables={
        "input-cursor-background": AMBER,
        "input-cursor-foreground": BLACK,
        "input-selection-background": FAINT,
        "border": FAINT,
        "border-blurred": FAINT,
    },
)

# Block letters for the title screen, one list of rows per letter.
_LETTERS = {
    "L": [" _     ", "| |    ", "| |    ", "| |___ ", "|_____|"],
    "A": ["    _    ", "   / \\   ", "  / _ \\  ", " / ___ \\ ", "/_/   \\_\\"],
    "N": [" _   _ ", "| \\ | |", "|  \\| |", "| |\\  |", "|_| \\_|"],
    "T": [" _____ ", "|_   _|", "  | |  ", "  | |  ", "  |_|  "],
    "E": [" _____ ", "| ____|", "|  _|  ", "| |___ ", "|_____|"],
    "R": [" ____  ", "|  _ \\ ", "| |_) |", "|  _ < ", "|_| \\_\\"],
}


def block_letters(word: str) -> str:
    # Rows stay the same width so centring keeps the letters lined up.
    return "\n".join("".join(_LETTERS[ch][r] for ch in word) for r in range(5))


def render_line(line: Line) -> Text | Align:
    if line.kind == "banner":
        return Align.center(Text(f"   {line.text}   ", style=BANNER_STYLE))
    text = line.text.upper() if line.kind == "room" else line.text
    return Text(text, style=LINE_STYLES.get(line.kind, LINE_STYLES["text"]))


class CommandInput(Input):
    """A one-line input with up/down command history."""

    BINDINGS = [
        Binding("up", "history(-1)", show=False),
        Binding("down", "history(1)", show=False),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.history: list[str] = []
        self._index: int | None = None
        self._draft = ""

    def remember(self, command: str) -> None:
        if command and (not self.history or self.history[-1] != command):
            self.history.append(command)
        self._index = None

    def action_history(self, step: int) -> None:
        if not self.history:
            return
        if self._index is None:
            if step > 0:
                return
            self._draft = self.value
            self._index = len(self.history)
        self._index = max(0, self._index + step)
        if self._index >= len(self.history):
            self._index = None
            self.value = self._draft
        else:
            self.value = self.history[self._index]
        self.cursor_position = len(self.value)


class TitleScreen(Screen):
    BINDINGS = [Binding("enter,space", "begin", "Begin", show=False)]

    def __init__(self, game: Game):
        super().__init__()
        self.game = game

    def compose(self) -> ComposeResult:
        with Vertical(id="title-box"):
            yield Static(Text(block_letters("LANTERN"), style=Style(color=AMBER, bold=True)), id="logo")
            yield Static("a text adventure engine", id="tagline")
            yield Static(self.game.world.title.upper(), id="story-title")
            yield Static("Press ENTER to begin", id="press-enter")
        yield Static(COPYRIGHT, id="copyright")

    def on_mount(self) -> None:
        self.set_interval(0.7, self._blink)

    def _blink(self) -> None:
        self.query_one("#press-enter").toggle_class("-dim")

    def action_begin(self) -> None:
        self.app.switch_screen(GameScreen(self.game))


class GameScreen(Screen):
    BINDINGS = [
        Binding("pageup", "scroll(-1)", show=False),
        Binding("pagedown", "scroll(1)", show=False),
    ]

    def __init__(self, game: Game):
        super().__init__()
        self.game = game

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(self.game.world.title.upper(), id="topbar-title")
            yield Static("", id="topbar-status")
        with Vertical(id="prompt-area"):
            with Horizontal(id="prompt-row"):
                yield Static(">", id="prompt")
                yield CommandInput(id="command", placeholder="type a command, e.g. LOOK")
            yield Static("HELP for commands  ·  ↑↓ history  ·  PgUp/PgDn scroll  ·  Ctrl+Q quit",
                         id="hints")
        with Vertical(id="transcript-area"):
            yield RichLog(id="transcript", wrap=True, min_width=20, auto_scroll=True)

    def on_mount(self) -> None:
        log = self.query_one("#transcript", RichLog)
        log.can_focus = False
        self.show(self.game.start())
        self.update_status()
        self.query_one("#command", CommandInput).focus()

    @property
    def transcript(self) -> RichLog:
        return self.query_one("#transcript", RichLog)

    def show(self, lines: list[Line]) -> None:
        for line in lines:
            self.transcript.write(render_line(line), expand=line.kind == "banner")

    def update_status(self) -> None:
        where, turns = self.game.status()
        self.query_one("#topbar-status", Static).update(f"{where.upper()}   TURN {turns}")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        box = self.query_one("#command", CommandInput)
        command = event.value.strip()
        box.value = ""
        box.placeholder = ""
        box.remember(command)
        self.transcript.write(Text(""))
        self.transcript.write(Text(f"> {command}", style=LINE_STYLES["echo"]))
        self.show(self.game.run(command))
        self.update_status()
        if self.game.quit_requested:
            box.disabled = True
            self.set_timer(0.8, self.app.exit)

    def action_scroll(self, direction: int) -> None:
        if direction < 0:
            self.transcript.scroll_page_up()
        else:
            self.transcript.scroll_page_down()


class LanternApp(App):
    CSS_PATH = "lantern.tcss"
    TITLE = "Lantern"

    def __init__(self, game: Game, show_title: bool = True):
        super().__init__()
        self.game = game
        self.show_title = show_title

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = THEME.name
        self.title = f"Lantern — {self.game.world.title}"
        self.push_screen(TitleScreen(self.game) if self.show_title else GameScreen(self.game))
