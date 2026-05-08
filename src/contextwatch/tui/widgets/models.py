from __future__ import annotations

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from contextwatch.clients.ollama import RunningModel


class ModelsPanel(Widget):
    DEFAULT_CSS = """
    ModelsPanel {
        border: solid $primary;
        padding: 0 1;
        height: auto;
        min-height: 6;
    }
    ModelsPanel .panel-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    ModelsPanel .model-name {
        text-style: bold;
    }
    ModelsPanel .warn {
        color: $warning;
    }
    ModelsPanel .ok {
        color: $success;
    }
    ModelsPanel .dim {
        color: $text-muted;
    }
    """

    models: reactive[list[RunningModel]] = reactive([], layout=True)

    def compose(self) -> ComposeResult:
        yield Static("Loaded Models", classes="panel-title")
        yield Static("", id="models-body")

    def watch_models(self, models: list[RunningModel]) -> None:
        self._refresh_body(models)

    def on_mount(self) -> None:
        self._refresh_body([])

    def _refresh_body(self, models: list[RunningModel]) -> None:
        body = self.query_one("#models-body", Static)
        if not models:
            body.update("[dim]No models currently loaded[/dim]")
            return

        lines = []
        for m in models:
            ctx_bar = self._bar(0, m.num_ctx, m.num_ctx)  # fill unknown until perf data
            vram_str = f"{m.vram_gb:.1f} GB"
            ram_str = f"{m.ram_gb:.1f} GB"
            ram_warn = "" if m.fully_in_vram else " [warn]⚠ RAM spill[/warn]"

            lines.append(
                f"[model-name]{m.name}[/model-name]  "
                f"[dim]{m.parameter_size} {m.quantization}[/dim]"
            )
            lines.append(f"  ctx window : {m.num_ctx:,} tokens")
            lines.append(f"  VRAM       : {vram_str}{ram_warn}")
            if not m.fully_in_vram:
                lines.append(f"  [warn]RAM spill : {ram_str}[/warn]")
            lines.append("")

        body.update("\n".join(lines))

    @staticmethod
    def _bar(filled: int, total: int, width: int = 20) -> str:
        if total == 0:
            return "░" * width
        ratio = min(filled / total, 1.0)
        n = int(ratio * width)
        return "█" * n + "░" * (width - n)
