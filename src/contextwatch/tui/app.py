from __future__ import annotations

import asyncio
import math

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Footer, Header
from textual import work

from contextwatch import config as cfg_mod
from contextwatch.clients.ollama import OllamaClient
from contextwatch.clients.openweb import OpenWebClient
from contextwatch.tui.widgets.actions import ChatsPanel
from contextwatch.tui.widgets.models import ModelsPanel
from contextwatch.tui.widgets.perf import PerfPanel, PerfState


class ContextWatchApp(App):
    CSS = """
    Screen {
        layout: vertical;
    }
    #top-row {
        layout: horizontal;
        height: auto;
        min-height: 10;
    }
    ModelsPanel { width: 1fr; }
    PerfPanel   { width: 1fr; }
    ChatsPanel  { height: auto; min-height: 12; }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("b", "benchmark", "Benchmark"),
        Binding("c", "clear_context", "Clear ctx"),
        Binding("k", "compact_chat", "Compact chat"),
        Binding("l", "login", "Login"),
        Binding("?", "help", "Help"),
    ]

    TITLE = "ContextWatch — Local LLM Monitor"

    def __init__(self) -> None:
        super().__init__()
        self._cfg = cfg_mod.load()
        self._ollama = OllamaClient(self._cfg.ollama.url)
        self._openweb = OpenWebClient(
            self._cfg.openweb.url, self._cfg.openweb.auth_token
        )
        self._poll_task: asyncio.Task | None = None
        self._perf_state = PerfState()

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="top-row"):
            yield ModelsPanel(id="models-panel")
            yield PerfPanel(id="perf-panel")
        yield ChatsPanel(id="chats-panel")
        yield Footer()

    async def on_mount(self) -> None:
        self._poll_task = asyncio.create_task(self._poll_loop())
        self._startup()

    async def on_unmount(self) -> None:
        if self._poll_task:
            self._poll_task.cancel()
        await self._ollama.close()
        await self._openweb.close()

    # ------------------------------------------------------------------
    # Auth — must run inside @work so push_screen_wait is allowed
    # ------------------------------------------------------------------

    @work
    async def _startup(self) -> None:
        if self._cfg.openweb.auth_token:
            ok = await self._openweb.authenticated()
            if ok:
                await self._load_chats()
                return
            # Stored token expired — clear and fall through to login
            self._cfg.openweb.jwt_token = ""
            self._cfg.openweb.api_key = ""
            cfg_mod.save(self._cfg)
        await self._login_flow()

    @work
    async def _show_login(self) -> None:
        """Called from action_login (top-level, safe to await push_screen_wait)."""
        await self._login_flow()

    async def _login_flow(self) -> None:
        """Core login logic — must only be called from inside a @work method."""
        from contextwatch.tui.login import LoginScreen
        token = await self.push_screen_wait(LoginScreen())
        if token:
            self._cfg.openweb.jwt_token = token
            cfg_mod.save(self._cfg)
            self._openweb.set_token(token)
            await self._load_chats()
            self.query_one("#chats-panel", ChatsPanel).api_key_missing = False
        else:
            self.query_one("#chats-panel", ChatsPanel).api_key_missing = True

    # ------------------------------------------------------------------
    # Chat selection → context fill update
    # ------------------------------------------------------------------

    def on_data_table_row_highlighted(self, event) -> None:
        """Fetch full chat on selection so context fill shows real token count."""
        chat_id = event.row_key.value
        if chat_id:
            self._fetch_chat_tokens(chat_id)

    @work
    async def _fetch_chat_tokens(self, chat_id: str) -> None:
        chat = await self._openweb.get_chat(chat_id)
        if chat:
            self._perf_state = PerfState(
                benchmark=self._perf_state.benchmark,
                models=self._perf_state.models,
                prompt_tokens=chat.estimated_tokens,
                benchmarking=self._perf_state.benchmarking,
            )
            self.query_one("#perf-panel", PerfPanel).state = self._perf_state

    # ------------------------------------------------------------------
    # Polling
    # ------------------------------------------------------------------

    async def _poll_loop(self) -> None:
        tick = 0
        while True:
            await self._refresh_models()
            if tick % 3 == 0:   # every ~6s
                await self._refresh_context_fill()
            if tick % 15 == 0:  # every ~30s
                await self._load_chats()
            tick += 1
            await asyncio.sleep(2)

    async def _refresh_context_fill(self) -> None:
        chat_id = self.query_one("#chats-panel", ChatsPanel).selected_chat_id()
        if not chat_id:
            return
        chat = await self._openweb.get_chat(chat_id)
        if chat:
            self._perf_state = PerfState(
                benchmark=self._perf_state.benchmark,
                models=self._perf_state.models,
                prompt_tokens=chat.estimated_tokens,
                benchmarking=self._perf_state.benchmarking,
            )
            self.query_one("#perf-panel", PerfPanel).state = self._perf_state

    async def _refresh_models(self) -> None:
        models = await self._ollama.running_models()
        self.query_one("#models-panel", ModelsPanel).models = models
        self._perf_state = PerfState(
            benchmark=self._perf_state.benchmark,
            models=models,
            prompt_tokens=self._perf_state.prompt_tokens,
            benchmarking=self._perf_state.benchmarking,
        )
        self.query_one("#perf-panel", PerfPanel).state = self._perf_state

    async def _load_chats(self) -> None:
        chats = await self._openweb.list_chats()
        self.query_one("#chats-panel", ChatsPanel).chats = chats
        # Show context fill for first chat immediately
        if chats:
            self._fetch_chat_tokens(chats[0].id)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    async def action_refresh(self) -> None:
        await self._refresh_models()
        await self._load_chats()

    async def action_login(self) -> None:
        self._show_login()

    async def action_benchmark(self) -> None:
        models = self._perf_state.models
        if not models:
            self.notify("No model loaded — load a model first.", severity="warning")
            return

        model_name = models[0].name
        self._perf_state = PerfState(
            benchmark=None, models=models,
            prompt_tokens=self._perf_state.prompt_tokens, benchmarking=True,
        )
        self.query_one("#perf-panel", PerfPanel).state = self._perf_state
        self.notify(f"Benchmarking {model_name}…")

        result = await self._ollama.benchmark(model_name)
        if result:
            self._perf_state = PerfState(
                benchmark=result, models=models,
                prompt_tokens=result.prompt_tokens, benchmarking=False,
            )
            self.notify(f"Done: {result.tokens_per_sec:.1f} t/s")
        else:
            self._perf_state = PerfState(
                benchmark=None, models=models, prompt_tokens=0, benchmarking=False,
            )
            self.notify("Benchmark failed — check Ollama connection.", severity="error")

        self.query_one("#perf-panel", PerfPanel).state = self._perf_state

    async def action_clear_context(self) -> None:
        models = self._perf_state.models
        if not models:
            self.notify("No model loaded.", severity="warning")
            return

        model_name = models[0].name
        self.notify(f"Unloading {model_name}…")
        ok = await self._ollama.unload_model(model_name)
        if ok:
            self.notify(f"{model_name} unloaded — KV cache cleared.")
            self._perf_state = PerfState()
            await self._refresh_models()
        else:
            self.notify("Failed to unload model.", severity="error")

    async def action_compact_chat(self) -> None:
        if not self._cfg.openweb.auth_token:
            self.notify("Not logged in to Open WebUI. Press L to log in.", severity="warning")
            return
        chat_id = self.query_one("#chats-panel", ChatsPanel).selected_chat_id()
        if not chat_id:
            self.notify("Select a chat first (arrow keys).", severity="warning")
            return
        if not self._perf_state.models:
            self.notify("No model loaded — load a model to generate the summary.", severity="warning")
            return
        # Hand off to a worker so the TUI stays responsive during summarization
        self._compact_worker(chat_id, self._perf_state.models[0].name)

    @work
    async def _compact_worker(self, chat_id: str, model_name: str) -> None:
        chats_panel = self.query_one("#chats-panel", ChatsPanel)

        chats_panel.status_msg = "[dim]Fetching chat…[/dim]"
        chat = await self._openweb.get_chat(chat_id)
        if not chat or not chat.messages:
            self.notify("Could not fetch chat or it is empty.", severity="error")
            chats_panel.status_msg = ""
            return

        messages = chat.messages
        total = len(messages)

        if total <= 2:
            self.notify("Chat is too short to compact (≤ 2 messages).", severity="warning")
            chats_panel.status_msg = ""
            return

        # Keep the most recent 10% verbatim (at least 2 messages)
        keep_count = max(2, math.ceil(total * 0.10))
        summarize_count = total - keep_count
        messages_to_summarize = messages[:summarize_count]
        messages_to_keep = messages[summarize_count:]

        chats_panel.status_msg = (
            f"[dim]Summarizing {summarize_count} messages, keeping {keep_count} recent…[/dim]"
        )
        summary = await self._ollama.summarize(model_name, messages_to_summarize)
        if not summary:
            self.notify("Summarization failed.", severity="error")
            chats_panel.status_msg = ""
            return

        new_messages = [
            {
                "role": "system",
                "content": (
                    f"[Conversation compacted by ContextWatch: "
                    f"{summarize_count} older messages summarized, "
                    f"{keep_count} recent messages preserved below]"
                ),
            },
            {"role": "assistant", "content": f"**Summary of older conversation**\n\n{summary}"},
            *messages_to_keep,
        ]

        chats_panel.status_msg = "[dim]Saving compacted chat…[/dim]"
        ok = await self._openweb.update_chat_messages(chat_id, new_messages)
        if ok:
            self.notify(
                f"Compacted: {summarize_count} msgs → summary + {keep_count} recent kept. "
                "Refresh your Open WebUI tab before chatting.",
                severity="information",
                timeout=12,
            )
            chats_panel.status_msg = "[ok]✓ Compacted — refresh Open WebUI tab before chatting[/ok]"
            await self._load_chats()
        else:
            self.notify("Failed to save — check Open WebUI logs.", severity="error")
            chats_panel.status_msg = "[warn]⚠ Save failed[/warn]"

    async def action_help(self) -> None:
        self.notify(
            "B=benchmark  C=clear KV cache  K=compact chat  L=login  R=refresh  Q=quit",
            timeout=6,
        )
