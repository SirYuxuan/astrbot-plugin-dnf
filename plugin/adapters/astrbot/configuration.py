"""Keep command operations out of application replacement windows."""

from functools import wraps


def configuration_operation(handler):
    @wraps(handler)
    async def wrapped(self, event, *args, **kwargs):
        async with self.configuration.operation():
            async for result in handler(self, event, *args, **kwargs):
                yield result

    return wrapped


def bind_handler(handler, module_name, *, guarded=True):
    """Keep framework handler IDs stable when behavior moves into a submodule.

    AstrBot associates handlers with the Star module using function.__module__.
    The explicit registrations in main.py bind a fresh wrapper with that module
    before invoking any filter decorator; no dynamic scanning or mixin discovery.
    """

    @wraps(handler)
    async def entry(self, event):
        async for result in handler(self, event):
            yield result

    entry.__module__ = module_name
    entry.__qualname__ = f"DNF_Plugin.{handler.__name__}"
    return configuration_operation(entry) if guarded else entry
