"""AstrBot 插件入口：仅声明命令、组装适配器和转发生命周期。"""

from itertools import product
from pathlib import Path

from astrbot.api.event import filter
from astrbot.api.star import Context, Star, StarTools, register

from .plugin.adapters.astrbot.configuration import bind_handler
from .plugin.adapters.astrbot.handlers import agent, basic, eve, subscriptions
from .plugin.adapters.astrbot.handlers import dkp as dkp_handlers
from .plugin.adapters.astrbot.handlers import kb as kb_handlers
from .plugin.adapters.astrbot.notifications import AstrBotNotificationSender
from .plugin.adapters.astrbot.qa_reply import QaReplySender
from .plugin.application import PluginApplication
from .plugin.core.config import PluginConfig
from .plugin.core.remote_config import ConfigurationManager
from .plugin.core.storage import SQLiteStateStore
from .plugin.features.qq_identity.service import QqIdentityFeature


@register(
    "yuxuandnf",
    "Sir 丶雨轩",
    "烟雨机器人插件，支持 DNF 金币比例、油价、蛋价和 EVE 查询。",
    "v1.23",
)
class DNF_Plugin(Star):
    """保留历史插件标识及入口类名，兼容已有安装。"""

    def __init__(self, context: Context, config=None) -> None:
        super().__init__(context)
        self._context = context
        cfg = PluginConfig(config)
        self.qa_replies = QaReplySender(cfg)
        self._qq_bindings = cfg.get("qq_identity.bindings", [])
        store = SQLiteStateStore(
            StarTools.get_data_dir("yuxuandnf"),
            legacy_dir=Path(__file__).resolve().parent,
        )
        self._store = store
        self.qq_identity = QqIdentityFeature(store)
        self.app = PluginApplication(cfg, store, AstrBotNotificationSender(context, cfg))
        self.app.kb_watch.set_html_renderer(self.html_render)
        self.configuration = ConfigurationManager(cfg, store, self._apply_configuration)

    async def initialize(self) -> None:
        await self.configuration.start()
        await self.app.runtime.start()

    async def _apply_configuration(self, config):
        old = self.app
        candidate = None
        # Stop tasks before loading their persistent state into a new application.
        try:
            await old.runtime.stop()
            candidate = PluginApplication(
                config,
                self._store,
                AstrBotNotificationSender(self._context, config),
            )
            candidate.kb_watch.set_html_renderer(self.html_render)
            # Preserve in-memory fitting interactions and Agent queues/session locks.
            candidate.fitting = old.fitting
            candidate.weknora = old.weknora
            replies = QaReplySender(config)
            await candidate.runtime.start()
        except BaseException:
            if candidate is not None:
                await candidate.runtime.stop()
            await old.runtime.start()
            raise
        candidate.weknora.config = config
        candidate.weknora.enabled = bool(config.get("weknora.enabled", False))
        self.app = candidate
        self.qa_replies = replies
        self._qq_bindings = config.get("qq_identity.bindings", [])

    configuration_command = filter.command("config")(
        bind_handler(basic.configuration_command, __name__, guarded=False)
    )

    _HASH_COMMANDS = {
        "config": "configuration_command",
        "add": "qa_add",
        "help": "help",
        "status": "status",
        "金币比例": "dnf_gold_ratio",
        "油价": "oil_price",
        "蛋价": "egg_price",
        "rat": "rat",
        "subrat": "subrat",
        "info": "info",
        "lp": "lp",
        "dkp": "dkp",
        "dkprank": "dkp_rank",
        "qqid": "qq_id",
        "bind": "bind_qq",
        "fitt": "fitting",
        "tr": "translate",
        "nav": "navigation",
        "navrs": "navigation_security_agents",
        "where": "where",
        "fleet": "fleet",
        "timer": "timer",
        "ship": "ship",
        "舰船": "ship",
        "train": "ship_training",
        "kb": "kb",
        "kbinfo": "kb_info",
        "kbk": "kb_kills",
        "kbl": "kb_losses",
        "subkb": "subkb",
        "suballkb": "suballkb",
        "jita": "eve_market",
        "jt": "eve_market",
        "col": "eve_collection",
    }

    hash_command = filter.regex(
        r"^\s*#(?:config|add|help|status|金币比例|油价|蛋价|rat|subrat|info|lp|(?i:dkp|dkprank)|qqid|bind|fitt|tr|nav|navrs|where|fleet|timer|ship|舰船|train|kb|kbinfo|kbk|kbl|subkb|suballkb|jita|jt|col)(?:\s|$)"
    )(bind_handler(basic.hash_command, __name__, guarded=False))

    qa_add = filter.command("add")(bind_handler(basic.qa_add, __name__, guarded=True))

    qa_answer = filter.regex(r"^\s*\.")(bind_handler(basic.qa_answer, __name__, guarded=True))

    help = filter.command("help")(bind_handler(basic.help, __name__, guarded=True))

    status = filter.command("status")(bind_handler(basic.status, __name__, guarded=True))

    dnf_gold_ratio = filter.command("金币比例")(
        bind_handler(basic.dnf_gold_ratio, __name__, guarded=True)
    )

    oil_price = filter.command("油价")(bind_handler(basic.oil_price, __name__, guarded=True))

    egg_price = filter.command("蛋价")(bind_handler(basic.egg_price, __name__, guarded=True))

    rat = filter.command("rat")(bind_handler(eve.rat, __name__, guarded=True))

    subrat = filter.command("subrat")(bind_handler(subscriptions.subrat, __name__, guarded=True))

    info = filter.command("info")(bind_handler(eve.info, __name__, guarded=True))

    lp = filter.command("lp")(bind_handler(eve.lp, __name__, guarded=True))

    dkp = filter.command("dkp", alias={"DKP", "Dkp", "dKp", "dkP", "DKp", "DkP", "dKP"})(
        bind_handler(dkp_handlers.dkp, __name__, guarded=True)
    )

    dkp_rank = filter.command(
        "dkprank",
        alias={"".join(chars) for chars in product(*[(c, c.upper()) for c in "dkprank"])}
        - {"dkprank"},
    )(bind_handler(dkp_handlers.dkp_rank, __name__, guarded=True))

    bind_qq = filter.command("bind")(bind_handler(basic.bind_qq, __name__, guarded=True))

    qq_id = filter.command("qqid")(bind_handler(basic.qq_id, __name__, guarded=True))

    fitting = filter.command("fitt")(bind_handler(eve.fitting, __name__, guarded=True))

    fitting_input = filter.event_message_type(
        filter.EventMessageType.PRIVATE_MESSAGE, priority=100
    )(bind_handler(eve.fitting_input, __name__, guarded=True))

    translate = filter.command("tr")(bind_handler(eve.translate, __name__, guarded=True))

    navigation = filter.command("nav")(bind_handler(eve.navigation, __name__, guarded=True))

    navigation_security_agents = filter.command("navrs")(
        bind_handler(eve.navigation_security_agents, __name__, guarded=True)
    )

    where = filter.command("where")(bind_handler(eve.where, __name__, guarded=True))

    fleet = filter.command("fleet")(bind_handler(eve.fleet, __name__, guarded=True))

    timer = filter.command("timer")(bind_handler(eve.timer, __name__, guarded=True))

    ship = filter.command("ship", alias={"舰船"})(bind_handler(eve.ship, __name__, guarded=True))

    ship_training = filter.command("train")(bind_handler(eve.ship_training, __name__, guarded=True))

    kb = filter.command("kb")(bind_handler(kb_handlers.kb, __name__, guarded=True))

    kb_info = filter.command("kbinfo")(bind_handler(kb_handlers.kb_info, __name__, guarded=True))

    kb_kills = filter.command("kbk")(bind_handler(kb_handlers.kb_kills, __name__, guarded=True))

    kb_losses = filter.command("kbl")(bind_handler(kb_handlers.kb_losses, __name__, guarded=True))

    subkb = filter.command("subkb")(bind_handler(subscriptions.subkb, __name__, guarded=True))

    suballkb = filter.command("suballkb")(
        bind_handler(subscriptions.suballkb, __name__, guarded=True)
    )

    eve_market = filter.command("jita", alias={"jt"})(
        bind_handler(eve.eve_market, __name__, guarded=True)
    )

    eve_collection = filter.command("col")(bind_handler(eve.eve_collection, __name__, guarded=True))

    weknora_fallback = filter.event_message_type(filter.EventMessageType.ALL, priority=-10000)(
        bind_handler(agent.weknora_fallback, __name__, guarded=True)
    )

    weknora_reset = filter.command("new", priority=100)(
        bind_handler(agent.weknora_reset, __name__, guarded=True)
    )

    async def terminate(self) -> None:
        await self.configuration.stop()
        await self.app.runtime.stop()
