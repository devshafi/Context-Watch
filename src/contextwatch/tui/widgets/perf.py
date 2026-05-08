from __future__ import annotations

from dataclasses import dataclass

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import ProgressBar, Static

from contextwatch.clients.ollama import BenchmarkResult, RunningModel


@dataclass
class PerfState:
    benchmark: BenchmarkResult | None = None
    models: list[RunningModel] = None
    prompt_tokens: int = 0   # last known filled context tokens
    benchmarking: bool = False

    def __post_init__(self):
        if self.models is None:
            self.models = []


class PerfPanel(Widget):
    DEFAULT_CSS = """
    PerfPanel {
        border: solid $primary;
        padding: 0 1;
        height: auto;
        min-height: 6;
    }
    PerfPanel .panel-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    PerfPanel .warn { color: $warning; }
    PerfPanel .ok   { color: $success; }
    PerfPanel .dim  { color: $text-muted; }
    PerfPanel #ctx-bar { margin: 1 0; }
    """

    state: reactive[PerfState] = reactive(PerfState, layout=True)

    def compose(self) -> ComposeResult:
        yield Static("Performance & Diagnosis", classes="panel-title")
        yield Static("", id="perf-body")
        yield Static("Context fill", id="ctx-label")
        yield ProgressBar(total=100, show_eta=False, id="ctx-bar")

    def watch_state(self, s: PerfState) -> None:
        self._refresh(s)

    def on_mount(self) -> None:
        self._refresh(PerfState())

    def _refresh(self, s: PerfState) -> None:
        body = self.query_one("#perf-body", Static)
        bar = self.query_one("#ctx-bar", ProgressBar)
        label = self.query_one("#ctx-label", Static)

        lines = []

        if s.benchmarking:
            lines.append("[dim]Running benchmark…[/dim]")
        elif s.benchmark:
            b = s.benchmark
            tps_color = "ok" if b.tokens_per_sec >= 8 else "warn"
            lines.append(f"Tokens/sec     : [{tps_color}]{b.tokens_per_sec:.1f} t/s[/{tps_color}]")
            lines.append(f"Prompt eval    : {b.prompt_eval_ms:.0f} ms/tok")
            if b.load_ms > 100:
                lines.append(f"[warn]Load time      : {b.load_ms:.0f} ms (model was reloaded)[/warn]")
        else:
            lines.append("[dim]Press \\[B] to benchmark current speed[/dim]")

        lines.append("")

        # Diagnosis
        diag = self._diagnose(s)
        lines.extend(diag)

        body.update("\n".join(lines))

        # Context fill bar
        if s.models:
            m = s.models[0]
            filled = s.prompt_tokens
            total = m.num_ctx
            if total > 0:
                pct = min(int(filled / total * 100), 100)
                label.update(f"Context fill: {filled:,} / {total:,} tokens")
                bar.progress = pct
            else:
                label.update("Context fill: unknown")
                bar.progress = 0
        else:
            label.update("Context fill: no model loaded")
            bar.progress = 0

    def _diagnose(self, s: PerfState) -> list[str]:
        lines = []
        if not s.models:
            lines.append("[dim]No model loaded[/dim]")
            return lines

        m = s.models[0]

        if not m.fully_in_vram:
            lines.append(f"[warn]⚠  Model partially in RAM ({m.ram_gb:.1f} GB spill) — slower inference[/warn]")
        else:
            lines.append("[ok]✓  Model fully in VRAM[/ok]")

        if s.prompt_tokens > 0 and m.num_ctx > 0:
            ratio = s.prompt_tokens / m.num_ctx
            if ratio > 0.9:
                lines.append("[warn]⚠  Context >90% full — generation will be very slow[/warn]")
            elif ratio > 0.75:
                lines.append("[warn]⚠  Context >75% full — consider compacting[/warn]")
            else:
                lines.append(f"[ok]✓  Context {ratio*100:.0f}% used[/ok]")

        if s.benchmark and s.benchmark.tokens_per_sec < 5:
            lines.append("[warn]⚠  Generation below 5 t/s — GPU may be overloaded or model too large[/warn]")

        return lines
