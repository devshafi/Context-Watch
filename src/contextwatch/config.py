import os
import sys
from pathlib import Path
from dataclasses import dataclass, field

try:
    import toml
except ImportError:
    print("Missing dependency: pip install toml", file=sys.stderr)
    sys.exit(1)

CONFIG_DIR = Path.home() / ".config" / "contextwatch"
CONFIG_PATH = CONFIG_DIR / "config.toml"

DEFAULT_CONFIG = {
    "ollama": {
        "url": "http://localhost:11434",
    },
    "openweb": {
        "url": "http://localhost:3000",
        "api_key": "",   # API key OR jwt_token — either works
        "jwt_token": "",
    },
}


@dataclass
class OllamaConfig:
    url: str = "http://localhost:11434"


@dataclass
class OpenWebConfig:
    url: str = "http://localhost:3000"
    api_key: str = ""
    jwt_token: str = ""

    @property
    def auth_token(self) -> str:
        """Return whichever token is available (API key takes priority)."""
        return self.api_key or self.jwt_token


@dataclass
class Config:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    openweb: OpenWebConfig = field(default_factory=OpenWebConfig)


def load() -> Config:
    if not CONFIG_PATH.exists():
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            toml.dump(DEFAULT_CONFIG, f)
        return Config()

    raw = toml.load(CONFIG_PATH)
    ollama_raw = raw.get("ollama", {})
    openweb_raw = raw.get("openweb", {})
    return Config(
        ollama=OllamaConfig(url=ollama_raw.get("url", DEFAULT_CONFIG["ollama"]["url"])),
        openweb=OpenWebConfig(
            url=openweb_raw.get("url", DEFAULT_CONFIG["openweb"]["url"]),
            api_key=openweb_raw.get("api_key", ""),
            jwt_token=openweb_raw.get("jwt_token", ""),
        ),
    )


def save(cfg: Config) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "ollama": {"url": cfg.ollama.url},
        "openweb": {
            "url": cfg.openweb.url,
            "api_key": cfg.openweb.api_key,
            "jwt_token": cfg.openweb.jwt_token,
        },
    }
    with open(CONFIG_PATH, "w") as f:
        toml.dump(data, f)
