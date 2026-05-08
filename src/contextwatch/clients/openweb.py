from __future__ import annotations

from dataclasses import dataclass, field

import httpx


@dataclass
class Chat:
    id: str
    title: str
    messages: list[dict] = field(default_factory=list)

    @property
    def message_count(self) -> int:
        return len(self.messages)

    @property
    def estimated_tokens(self) -> int:
        total_words = sum(
            len(str(m.get("content", "")).split())
            for m in self.messages
        )
        return int(total_words * 1.3)


class OpenWebClient:
    def __init__(self, base_url: str, token: str = "") -> None:
        self._base = base_url.rstrip("/")
        self._token = token
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._http = httpx.AsyncClient(
            base_url=self._base, headers=headers, timeout=30.0
        )

    def set_token(self, token: str) -> None:
        self._token = token
        self._http.headers["Authorization"] = f"Bearer {token}"

    async def close(self) -> None:
        await self._http.aclose()

    async def login(self, email: str, password: str) -> str | None:
        """Sign in and return the JWT token, or None on failure."""
        try:
            r = await self._http.post(
                "/api/v1/auths/signin",
                json={"email": email, "password": password},
                timeout=10.0,
            )
            if r.status_code == 200:
                token = r.json().get("token", "")
                if token:
                    self.set_token(token)
                return token
            return None
        except Exception:
            return None

    async def list_chats(self, limit: int = 20) -> list[Chat]:
        try:
            r = await self._http.get("/api/v1/chats/", params={"page": 1})
            r.raise_for_status()
            data = r.json()
        except Exception:
            return []

        chats = []
        for item in data[:limit]:
            chats.append(Chat(
                id=item.get("id", ""),
                title=item.get("title", "Untitled"),
            ))
        return chats

    async def get_chat(self, chat_id: str) -> Chat | None:
        try:
            r = await self._http.get(f"/api/v1/chats/{chat_id}")
            r.raise_for_status()
            data = r.json()
        except Exception:
            return None

        raw_chat = data.get("chat", data)
        messages = self._extract_messages(raw_chat)

        return Chat(
            id=data.get("id", chat_id),
            title=data.get("title", "Untitled"),
            messages=messages,
        )

    def _extract_messages(self, raw_chat: dict) -> list[dict]:
        # Flat list format
        if isinstance(raw_chat.get("messages"), list):
            return raw_chat["messages"]

        # History dict format: {messages: {id: {role, content, ...}}, currentId: ...}
        history = raw_chat.get("history", {})
        msg_dict = history.get("messages", {})
        if not msg_dict:
            return []

        root = next(
            (m for m in msg_dict.values() if not m.get("parentId")), None
        )
        if not root:
            return list(msg_dict.values())

        ordered = []
        current = root
        while current:
            ordered.append({"role": current.get("role", ""), "content": current.get("content", "")})
            children = current.get("childrenIds", [])
            current = msg_dict.get(children[0]) if children else None

        return ordered

    async def update_chat_messages(self, chat_id: str, new_messages: list[dict]) -> bool:
        import time
        try:
            r = await self._http.get(f"/api/v1/chats/{chat_id}")
            r.raise_for_status()
            full = r.json()
        except Exception:
            return False

        raw_chat = full.get("chat", full)

        # Reconstruct the linked-list history format that Open WebUI v0.8.x expects.
        # Writing a flat "messages" list is silently ignored by Open WebUI.
        now = int(time.time())
        new_msg_dict: dict = {}
        prev_id: str | None = None
        last_id: str | None = None
        for i, msg in enumerate(new_messages):
            msg_id = f"compacted-{i}"
            new_msg_dict[msg_id] = {
                "id": msg_id,
                "role": msg["role"],
                "content": msg["content"],
                "parentId": prev_id,
                "childrenIds": [f"compacted-{i + 1}"] if i < len(new_messages) - 1 else [],
                "timestamp": now,
            }
            prev_id = msg_id
            last_id = msg_id

        raw_chat["history"] = {"messages": new_msg_dict, "currentId": last_id}
        # Open WebUI also reads the flat "messages" array for display — update it too
        raw_chat["messages"] = list(new_msg_dict.values())

        try:
            r = await self._http.post(
                f"/api/v1/chats/{chat_id}",
                json={"chat": raw_chat},
            )
            return r.status_code == 200
        except Exception:
            return False

    async def authenticated(self) -> bool:
        """Returns True if the current token gives access to the chats API."""
        if not self._token:
            return False
        try:
            r = await self._http.get("/api/v1/chats/", params={"page": 1}, timeout=5.0)
            return r.status_code == 200
        except Exception:
            return False

    async def reachable(self) -> bool:
        try:
            r = await self._http.get("/api/version", timeout=3.0)
            return r.status_code == 200
        except Exception:
            return False
