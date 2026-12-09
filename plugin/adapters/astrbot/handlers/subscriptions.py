from ..commands import query_result, resolve_qq
from ..identity import event_identity


def identity(self, event):
    return event_identity(event, resolve_qq(event, self.qq_identity.bindings(self._qq_bindings)))


async def subrat(self, event):
    """Subscribe a business QQ to this bot's actual private destination."""
    yield await query_result(
        event, "RAT 订阅", self.app.rat_subscription.subscribe, identity(self, event)
    )


async def subkb(self, event):
    """OneBot keeps private delivery; official QQ/KOOK use the actual session."""
    yield await query_result(event, "KB 订阅", self.app.kb_watch.subscribe, identity(self, event))


async def suballkb(self, event):
    yield await query_result(
        event,
        "联盟 KB 订阅",
        self.app.kb_watch.subscribe,
        identity(self, event),
        alliance=True,
    )
