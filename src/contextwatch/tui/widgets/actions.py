from __future__ import annotations

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import DataTable, Static

from contextwatch.clients.openweb import Chat


class ChatsPanel(Widget):
    DEFAULT_CSS = """
    ChatsPanel {
        border: solid $primary;
        padding: 0 1;
        height: auto;
        min-height: 8;
    }
    ChatsPanel .panel-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    ChatsPanel DataTable {
        height: auto;
        max-height: 10;
    }
    ChatsPanel .status {
        margin-top: 1;
        height: 1;
    }
    """

    chats: reactive[list[Chat]] = reactive([], layout=True)
    status_msg: reactive[str] = reactive("")
    api_key_missing: reactive[bool] = reactive(False)

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._selected_chat_id: str | None = None

    def compose(self) -> ComposeResult:
        yield Static("Open WebUI — Recent Chats", classes="panel-title")
        yield Static("", id="ow-warning")
        yield DataTable(id="chats-table", cursor_type="row")
        yield Static("", classes="status", id="action-status")
        yield Static(
            r"  \[C] Unload model   \[K] Compact selected chat   \[R] Refresh",
            id="keybinds-hint",
        )

    def on_mount(self) -> None:
        table = self.query_one("#chats-table", DataTable)
        table.add_columns("Title", "Messages", "~Tokens")
        self._refresh_table(self.chats)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self._selected_chat_id = event.row_key.value

    def watch_chats(self, chats: list[Chat]) -> None:
        self._selected_chat_id = None
        self._refresh_table(chats)

    def watch_api_key_missing(self, missing: bool) -> None:
        warning = self.query_one("#ow-warning", Static)
        if missing:
            warning.update("[warn]⚠  Not logged in to Open WebUI. Press \\[L] to log in.[/warn]")
        else:
            warning.update("")

    def watch_status_msg(self, msg: str) -> None:
        self.query_one("#action-status", Static).update(msg)

    def _refresh_table(self, chats: list[Chat]) -> None:
        try:
            table = self.query_one("#chats-table", DataTable)
        except Exception:
            return
        table.clear()
        if not chats:
            return
        for chat in chats:
            table.add_row(
                chat.title[:60],
                str(chat.message_count),
                f"~{chat.estimated_tokens:,}",
                key=chat.id,
            )
        # Auto-select first row
        if chats:
            self._selected_chat_id = chats[0].id

    def selected_chat_id(self) -> str | None:
        return self._selected_chat_id
