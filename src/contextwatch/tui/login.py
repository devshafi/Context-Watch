from __future__ import annotations

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static


class LoginScreen(Screen):
    """Shown when no Open WebUI token is stored."""

    DEFAULT_CSS = """
    LoginScreen {
        align: center middle;
    }
    #login-box {
        width: 60;
        height: auto;
        border: solid $primary;
        padding: 1 2;
    }
    #login-box Label {
        margin-bottom: 1;
    }
    #login-box Input {
        margin-bottom: 1;
    }
    #login-error {
        color: $error;
        height: 1;
        margin-bottom: 1;
    }
    #login-buttons {
        layout: horizontal;
    }
    #btn-login {
        margin-right: 1;
    }
    #btn-skip {
        color: $text-muted;
    }
    """

    def compose(self) -> ComposeResult:
        from textual.containers import Vertical, Horizontal
        with Vertical(id="login-box"):
            yield Static("Open WebUI Login", id="login-title")
            yield Label("Email")
            yield Input(placeholder="you@example.com", id="email-input")
            yield Label("Password")
            yield Input(placeholder="password", password=True, id="password-input")
            yield Static("", id="login-error")
            with Horizontal(id="login-buttons"):
                yield Button("Log in", variant="primary", id="btn-login")
                yield Button("Skip (Ollama only)", id="btn-skip")

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-skip":
            self.dismiss(None)
            return

        email = self.query_one("#email-input", Input).value.strip()
        password = self.query_one("#password-input", Input).value

        if not email or not password:
            self.query_one("#login-error", Static).update("Email and password are required.")
            return

        self.query_one("#login-error", Static).update("[dim]Logging in…[/dim]")
        self.query_one("#btn-login", Button).disabled = True

        token = await self.app._openweb.login(email, password)

        if token:
            self.dismiss(token)
        else:
            self.query_one("#login-error", Static).update("Login failed. Check email/password.")
            self.query_one("#btn-login", Button).disabled = False

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        # Enter in either field triggers login
        await self.on_button_pressed(
            Button.Pressed(self.query_one("#btn-login", Button))
        )
