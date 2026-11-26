"""Explicit model selection; selection is a user setting, never an intent route."""

from ..domain import ChatModel, UserError


class ModelCatalog:
    def __init__(self, clients: dict[str, ChatModel], default: str):
        self.clients, self.default = clients, default

    def select(self, name: str = "auto") -> ChatModel:
        name = self.default if name == "auto" else name
        if name not in self.clients:
            raise UserError("unsupportedModel")
        return self.clients[name]

    def alternatives(self, selected: ChatModel) -> list[ChatModel]:
        # Flash is the bounded fallback for a failed Pro request.
        flash = self.clients.get("deepseek-flash")
        return [flash] if flash is not None and flash is not selected else []

    def choices(self) -> list[dict]:
        return [{"id": name, "label": name, 'supports_images':bool(getattr(client,'supports_images',False))} for name,client in self.clients.items()]
