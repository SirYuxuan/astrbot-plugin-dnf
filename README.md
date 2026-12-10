# 烟雨机器人插件

基于 AstrBot 的查询插件，提供 **DNF 金币比例、油价、蛋价和 EVE** 查询。所有命令兼容 `/` 和 `#` 前缀。
保留历史插件标识 `yuxuandnf`，便于已有安装直接升级。

## 架构更新（v1.24）

- 命令行为拆分至 `plugin/adapters/astrbot/handlers/`，入口只保留显式注册、装配和生命周期。
- 通知统一使用 `NotificationSender` 与 `NotificationTarget`，通过 AstrBot UMO 路由官方 QQ、OneBot 与 KOOK。
- `_conf_schema.json` 成为字段、类型和默认值的唯一来源，Nacos YAML 与 WebUI 共用该配置模型。
- 生产状态使用插件数据目录的 `state.sqlite3`。旧 JSON 首次读取时自动迁移，保留原文件；订阅、绑定、Agent 会话及去重记录不会因重构重置。
- KB 新增持久待发队列，失败退避重试；取消订阅会清理待发消息。管理员维护快照可运行 `scripts/export_state.py 数据目录 新快照目录`，恢复使用同版本插件。

## 功能与命令

以下指令使用 AstrBot 配置的唤醒前缀（示例为 `/`），并可在“插件 → 管理行为 → 指令”中启停和管理。

| 功能 | 命令示例 | 说明 |
| --- | --- | --- |
| 插件帮助 | `/help` | 显示烟雨机器人插件指令帮助 |
| 自定义问答 | `/add .xx 解答内容` | 添加或更新全局问答，支持 Markdown；发送 `.xx` 即回复；所有用户均可维护 |
| DNF 金币比例 | `/金币比例` | 查询 DD373 金币比例；支持按阈值监控波动 |
| 地区油价 | `/油价 河南` | 查询地区油价；支持每日变动推送 |
| 行驶成本 | `/油价 河南 92 7.5` | 按默认 100 公里计算成本 |
| 指定里程成本 | `/油价 河南 95 8 500` | 油耗单位为升/百公里，里程单位为公里 |
| 地区蛋价 | `/蛋价 平舆` | 查询蛋价；支持每日群推送 |
| 历史蛋价 | `/蛋价 平舆 20260911` | 日期格式为 YYYYMMDD |
| EVE 角色收益 | `/rat` | 查询发送者绑定角色的 RAT 收益 |
| RAT 每日订阅 | `/subrat` | 切换订阅；每天北京时间 23:50 推送到发送者 QQ 私聊，再发一次取消 |
| EVE 角色信息 | `/info` | 查询发送者绑定的 EVE 角色信息 |
| EVE 配置导入 | `/fitt` | 仅 QQ 私聊，依次发送角色名、完整 EFT 配置；`/cancel` 或“取消”退出 |
| EVE 查价 | `/jt 毒蜥级` | `jita` 与 `jt` 完全等价，普通物品查吉他 4-4 |
| EVE 英文查价 | `/jita Gila` | 支持中文、英文和物品 ID |
| EVE 名称翻译 | `/tr raven` | 自动识别中英文；重名时列出候选与 ID，可用 `kind=type` 筛选 |
| EVE 导航 | `/nav ALL 吉他` | 为发送者 QQ 绑定的全部授权角色设置航点；指定角色可用 `/nav "角色名" 吉他` |
| EVE 安全代理 | `/navrs`、`/navrs 角色名` | 为 QQ 绑定的全部角色或指定角色设置安全代理 |
| PLEX | `/jt PLEX` | PLEX/伊甸币查询全球 PLEX 市场 |
| EVE 合计查价 | `/col 中级水晶` | 查询一个或多个匹配物品，并汇总最低卖价；也支持末尾数量 |
| KB 战绩 | `/kb Yuxan Axiom` | 按完整角色名查询 zKillboard 公开战绩 |
| EVE LP 收益 | `/lp`、`/lp Yuxan Nova` | 查询全部绑定角色或指定角色的无限燃烧收益统计 |
| 联盟 DKP | `/dkp [个人ID]` | 绑定联盟个人 ID 或实时查询本月与累计 DKP，指令忽略大小写 |
| KB 最近击杀/损失 | `/kbk 角色名`、`/kbl 角色名` | 按角色名获取最近一次击杀或损失，生成详细战报图片 |
| KB 角色战力报告 | `/kbinfo Yuxan Axiom` | 按角色名生成战力图片：四维评分、AI 战力点评、军团历史、常用与损失舰船、12 个月趋势、UTC+8 活跃时段和最近 10 条 KM；近期数据最多抽样 400 条 |
| 军团、联盟 KB | `/kb 军团 The Ninth Person`、`/kb 联盟 Brotherhood of Spacers` | 按完整名称查询军团或联盟统计 |
| 军团 KB 订阅 | `/subkb` | 官方 QQ/KOOK 在当前会话接收；OneBot 群内订阅、私聊接收 |
| 联盟 KB 订阅 | `/suballkb` | 在官方 QQ 群或 KOOK 频道订阅或取消联盟通知 |
| EVE 计时 | `/timer 2天2小时5分` | 计算指定时长后的 EVE 时间和北京时间 |
| EVE 状态 | `/status` | 查询 Tranquility 服务器状态和在线人数 |
| 舰船资料 | `/ship 乌鸦级` | 查询舰船槽位、挂点与角色/技能加成，返回图片卡片 |
| 舰船训练 | `/train 乌鸦级` | 查询发送者绑定角色驾驶舰船所需的立即训练时间 |

油耗、里程必须大于 0。油价数据源为 iamwawa.cn，蛋价数据源为 quotn.cn。

### Nacos YAML 动态配置（v1.22）

在 `nacos` 分组填写本地连接信息后启用：服务地址 `https://nacos.oofo.cc`，命名空间 ID `astrbot`，Group `ASTRBOT`，Data ID `yuxuandnf.yml`。Nacos 控制台中的配置类型选择 YAML。连接密码保存在 AstrBot 配置中，不写入仓库或业务 YAML。

```yaml
eve_dt:
  monitor_enabled: true
  notify_umo: "机器人ID:GroupMessage:会话ID"
  poll_interval_seconds: 30
```

- 启动时加载；默认每 60 秒检查一次（最短 30 秒），内容相同不会重启任务。
- `/config status` 查看启用状态、已应用版本和最近错误；`/config reload` 立即加载。兼容 `#config`，仅 AstrBot 机器人管理员可用，普通群管理员不自动取得权限。
- 远程业务字段覆盖本地同名字段，省略的字段继续使用本地配置及默认值。`nacos` 连接设置不允许远程修改；`weknora.api_key`、`dkp.token` 保留在 AstrBot 本地配置，也不允许写入远程 YAML。
- 解析采用安全 YAML 加载器，并校验已知字段、类型和数值范围。获取或应用失败继续使用原配置；启动时无法连接则尝试同一来源的最近有效缓存，再回退本地配置。
- 应用前暂停接收新的功能操作，等待当前请求结束，再停止旧任务、从本地状态构建新实例并启动。构建失败恢复旧任务；Agent 会话和配装交互对象保留。
- 订阅、QQ/联盟 ID 绑定、去重记录、Agent 会话映射保存在插件数据目录的 SQLite 中，不放入 Nacos。Nacos 连接信息变化后，需要在 AstrBot 中重载插件。

### 未匹配 / 指令转 WeKnora Agent（v1.21）

在插件配置的 `weknora` 分组中启用：

| 配置项 | 设置 |
| --- | --- |
| `enabled` | `true`；默认关闭 |
| `base_url` | `https://rag.oofo.cc/api/v1`；也支持只填服务根地址 |
| `api_key` | WeKnora API Key；留空时读取 `WEKNORA_API_KEY` 环境变量 |
| `agent_id` | 默认「烟雨机器人」：`6ea376a5-b1f1-4979-a1fd-10f82ea1b258` |
| `request_timeout_seconds` | 默认 120 秒 |

例如 `/新人怎么加入军团`：去掉开头 `/` 后把问题交给 Agent，汇总 SSE 回答后一次回复。Agent 图片引用使用 WeKnora 的公开临时链接，并通过 QQ 官方 Markdown 通道发送，避免图片显示为空。已有插件的原生命令、别名、命令组和已匹配的正则指令优先；参数错误、权限限制由原指令处理。`#` 消息、普通聊天和正在进行的配装交互不会触发此兜底。接管问题后会阻止 AstrBot 默认 LLM 再次回答。

私聊每人一条会话，标题为 `QQ-QQ号`；每个群共用一条会话，标题为 `Group-群标识`。优先使用 `/bind` 绑定的 QQ，群问题附带发言人昵称和用户标识。QQ 官方接口可能只提供 GroupOpenID，群标识使用其原值。不同群、私聊和机器人实例的上下文各自独立。上线后群聊首次提问建立共享会话，原有个人群聊历史保留；已有私聊关联继续使用。

会话永久保留本地关联，不因闲置、重启或重载自动新建。仅 `/new`（兼容 `#new`）主动重置：群聊限群主、群管理员或 AstrBot 管理员使用，重置全群；私聊所有人可用，只重置自己。官方平台未提供群管理身份时，须由 AstrBot 管理员执行。旧 `/reset` 不再由本插件处理。重置不删除 WeKnora 历史，下一条问题才新建会话。会话映射保存在插件数据目录 SQLite 的 `weknora_sessions.json` 逻辑状态中，旧 JSON 自动导入。更换 Key 继续尝试复用；更换服务或 Agent 提示先 `/new`。

同一群或私聊的问题和重置按接收顺序串行执行，最多排队 5 条（含正在处理的一条）。服务端会话不存在（404/410）时提示使用 `/new`，不自动重建。仅转发 `/` 未匹配问题，最多 8000 字，同时最多处理 4 个问题；回答最多保留 12000 字。思考过程和工具调用内容不发到聊天。

API Key 需有 `chat` 或 full-access 权限，应保存在插件配置或环境变量中，不要写进源码。

QQ 官方机器人仍受平台消息投递规则限制：群聊需要按平台要求 @机器人，让消息实际送达 AstrBot。此功能不能让机器人收到平台未投递的群消息。

EVE 停机通知支持配置 `eve_dt.notify_umo`，填写 AstrBot 会话 UMO 后会直接推送到指定会话；留空时继续使用 `notify_group_id`。

### 自定义问答 Markdown 与链接按钮（v1.11）

所有通过 `/add`（或 `#add`）保存的答案都会保留 Markdown 原文。在 QQ 官方机器人的群聊、单聊中以 Markdown 消息发送，已有答案同样生效。例如，整段一次发送：

```text
/add .ad **收购与运输服务**

收产出、收垃圾、收菜、收矿、收赏金券、盒子等挂 Yuxan Trade。

承接故事线快递 3000W，境内快递运输 388 ISK/m³，挂 Yuxan Hauler。

[制造下单](https://eden.oofo.cc/m)

可以带老板号声望，有需要请私聊。
```

QQ 只支持其开放平台允许的 Markdown 语法，最终样式以客户端为准。使用前需开通 Markdown 能力，并在 QQ 开放平台的消息 URL 白名单中添加 `eden.oofo.cc`。

插件配置中的「自定义问答 Markdown 与按钮」（`qa_reply`）：

- `enabled`：默认开启 QQ Markdown 回复，关闭后发送普通文字。
- `markdown_template_id`：留空发送原生 Markdown；仅有模板权限时填写已审核模板 ID。
- `markdown_text_param`：模板正文参数名，默认 `text`，对应模板正文 `{{.text}}`。
- `links`：每项格式为 `.关键词|按钮文字|https://地址`，默认 `.ad|制造下单|https://eden.oofo.cc/m`。同一问题最多 5 个按钮，每个按钮文字最多 10 字；清空列表即可只发送 Markdown。原生按钮还需 QQ 开放平台开放相应按钮能力。

正文继续通过 `/add` 编辑，按钮独立维护；配置修改后重载插件。其他平台及暂未适配的 QQ 频道场景使用原文，缺少的按钮网址会追加为文字链接。明确的权限拒绝或 SDK 不兼容会回退文字回复；超时、服务端异常或未返回消息 ID 时会记录日志，不自动重发，以免重复广告。插件不会创建或覆盖现有 `.ad` 文案。

### QQ 官方机器人身份绑定（v1.10）

QQ 官方机器人提供的是 OpenID，不能直接换算真实 QQ。先发送：

```text
/bind 1718018032
```

也支持 `#bind 1718018032`。绑定后，`rat`、`info`、`lp`、`nav`、`navrs`、`where`、`fleet` 和 `train` 自动使用填写的 QQ。DKP 使用独立的联盟个人 ID 绑定。再次发送 `/bind 新QQ号` 可以修改 QQ 绑定；相同号码重复绑定不会重复写入。

绑定关系按平台实例和用户标识隔离，保存在插件数据目录的 `qq_identity_bindings.json`，重启和更新后保留。该操作记录用户填写的 QQ，不代表完成 QQ 所有权验证；请填写自己的号码。群聊和私聊的 OpenID 可能不同，需要分别绑定。角色仍需在 https://dijiuren.top 绑定。

`/qqid` 或 `#qqid` 可以查看当前账号的绑定标识。管理员仍可在插件配置 `qq_identity.bindings` 中添加 `平台实例ID:OpenID=真实QQ号`；管理员配置优先，用户不能用 `/bind` 覆盖。OneBot / aiocqhttp 已直接提供数字 QQ 时无需绑定，也不允许改为其他号码。

`/subrat` 使用映射后的 QQ 查询报告，并以原生会话地址发送。官方 QQ 请在私聊中订阅；`/subkb` 在官方 QQ/KOOK 绑定当前会话，在 OneBot 保留群中订阅、私聊收件。`/fitt` 仍仅支持 OneBot / aiocqhttp 私聊。

### 自定义问答

发送 `/add .xx 解答 答` 保存后，发送 `.xx` 即回复 `解答 答`。答案支持空格与换行。
关键词含空格时使用英文引号，例如 `/add ".xx xx" 解答内容`，之后发送 `.xx xx`。
匹配完整关键词，忽略首尾空白，关键词内部连续空白按一个空格处理；大小写须一致。
群聊和私聊共用问答库，任何用户均可添加，重复添加同一关键词会覆盖答案。
数据保存在插件数据目录的 `qa_entries.json`，重启和更新后保留。

### 私聊配置导入

私聊发送 `/fitt` → 机器人提示“请输入角色名” → 发送完整角色名 →
机器人提示“请发送配置” → 发送完整 EFT 文本 → 返回配置导入成功或失败。
接口使用消息发送者的 QQ，不允许指定他人 QQ。配置可以保留换行，也支持 Markdown 代码块。
每步 5 分钟无操作后过期；发送 `/cancel` 或“取消”退出，重新发送 `/fitt` 从头开始。
发送其他 `/` 指令会结束当前导入并正常执行该指令。插件重载或机器人重启后需重新开始。
收到有效配置即结束输入会话，不自动重试写入请求；网络异常时先到游戏内确认结果，避免重复导入。

## 配置

AstrBot WebUI 根据 `_conf_schema.json` 生成配置页面。现有基础配置键保持不变：

- `platform`：主动推送平台名称，默认 `aiocqhttp`。
- `gold`：监控开关、推送群号、检测间隔、波动阈值。
- `oil`：监控开关、推送群号、地区列表、每日检查小时。
- `egg`：每日推送开关、推送群号、地区、检测间隔、展示条数。
- `rat`：查询接口、超时和每日私聊推送开关。
- `eve_dt`：EVE 每日 DT 提醒开关、推送群号、开服检测间隔和 ESI 状态地址。
- `kb`：zKillboard 请求超时、缓存时间、接口地址和 User-Agent。
- `kb_watch`：军团/联盟 ID、默认订阅 QQ 列表和 zKillboard R2Z2 实时流配置。
- `translate`：EVE 名称翻译接口地址和请求超时。
- `navigation`：EVE 航点接口地址和请求超时。
- `ship`：舰船资料、图标接口和请求超时。
- `eve`：候选结果数量、Fuzzwork/SDE/Adam4EVE 请求超时、行情缓存、Redis 地址和 User-Agent。

KB 查询支持角色、军团和联盟；未指定类型时仍按角色名查询。查询使用紧凑文本输出，包含威胁度、团战率、击杀及损失数量与金额、单杀、
ISK/舰船击损比和 zKillboard 详情链接。角色名通过 CCP ESI 精确解析，查询结果默认缓存
10 分钟；角色名包含空格时直接完整输入即可。

`/ship 乌鸦级` 使用 OOFO 舰船资料接口查询中英文名、描述、槽位、挂点及加成，再根据
返回的 `typeId` 获取实际舰船 PNG。图片会嵌入 HTML 后交给 AstrBot 截图并发送。
本地预览可运行 `uv run python scripts/ship_preview.py`，打开
`http://127.0.0.1:8766/eve-ship-card-preview.html`，输入舰船名称即可实时查询。

`/nav` 使用消息发送者的 QQ 绑定信息；`ALL`（不区分大小写）会为所有授权角色设置航点。
角色名或星系名含空格时使用英文引号，例如 `/nav "Yuxan Axiom" "New Caldari"`。
目的地可用星系中文名、英文名或 ID。角色须已授权 `esi-ui.write_waypoint.v1`，游戏客户端须在线；
回复会逐角色列出成功或失败原因。
`/navrs` 调用安全代理接口，为当前 QQ 绑定的全部角色设置安全代理；传角色名时只操作指定角色，名称含空格直接输入完整名称，例如 `/navrs Yuxan Axiom`。
请求数据分别为 `{"characterName":"ALL"}` 或 `{"characterName":"角色名"}`。

### EVE 初始化与命令

首次使用名称查询前，由 AstrBot 管理员执行：

```text
/jt 数据 更新
```

该操作从 CCP 官方 Tranquility SDE 下载约 100 MB 的 JSONL 压缩包，在后台线程中构建
`data/plugin_data/yuxuandnf/eve/eve.db`。更新过程中不会阻塞其他消息处理。

统一命令入口：

```text
/jt 三钛合金
/jita Tritanium
/jt 34
/jt PLEX
/jt 伊甸币
/jt 搜索 乌鸦
```

PLEX、伊甸币和物品 ID `44992` 使用 Global PLEX Market，并默认展示 500 个的总价；
其他物品默认查询吉他 4-4。结果只展示最低卖价、最高收价及两者的算术中间价。
输出不显示市场区域或图标；中文查询只显示中文物品名，英文查询只显示英文物品名。

普通名称查询会直接查询名称模糊匹配结果的价格，最多显示 `eve.search_result_limit` 个物品，
默认 5 个，无需再输入物品 ID。例如 `/jt 毒蜥级` 可返回毒蜥级本体及名称中包含
“毒蜥级”的其他物品及其价格。
如果查询词与某个官方中文名或英文名完全一致，则只查询该物品，不再扩展相似名称。
`/jt`、`/jita` 只回复文字价格，不请求历史行情，也不发送走势图图片。
当前行情使用 Fuzzwork：普通物品查询吉他 4-4 空间站，PLEX 查询全局市场；多个
匹配项只发起一次批量查价。运行时不请求 CCP ESI。
默认排除蓝图和涂装；只有查询词明确包含 `蓝图`/`Blueprint` 或 `涂装`/`SKIN` 时，
才会放开对应类别。

管理员可以维护全局别名；别名也可用作固定查询名称：

```text
/jt 别名 添加 小毒蛇 毒蜥级
/jt 别名 删除 小毒蛇
/jt 别名 列表
/jt 别名 添加 月卡 PLEX
/jt 数据 状态
```

行情分页和历史结果默认缓存在本机 Redis `redis://localhost:6379/0`，缓存前缀为
`yuxuandnf:eve`。Adam4EVE 历史默认缓存 6 小时，Redis 默认保留 12 小时。
Redis 不可用时会自动退回进程内缓存；将 `eve.redis_url` 留空可关闭 Redis。

本地测试查价消息效果（使用 CCP SDE 名称库和 Fuzzwork 真实行情）：

```bash
uv run python scripts/eve_preview.py
```

浏览器会自动打开 `http://127.0.0.1:8765`，可直接输入 `/jt 毒蜥` 等命令。首次运行会
下载并构建名称库；后续复用 `.eve-preview/eve.db`。如果本机 Redis 不可用会自动回退到
进程内缓存，也可使用 `--redis-url ''` 明确禁用 Redis。

**启用前请修改三个功能的推送群号**，默认值为历史配置，不适合所有部署。
监控默认开启；关闭某项 `monitor_enabled` 只停止其后台推送，不影响手动查询。
油价和蛋价每日任务使用服务器本地时间；RAT 和 EVE DT 明确使用北京时间。
金币、油价、蛋价、DT 均可配置 `notify_umo`，优先推送到指定 AstrBot 会话；留空时使用旧 OneBot 群号。

`/subrat` 每天北京时间 23:50 查询报告并推送到用户私聊。官方 QQ 必须私聊订阅，不能将群成员 OpenID
当作 C2C 地址。OneBot 保留群内订阅、私聊接收。订阅、发送日期保存在 SQLite，重载不立即补发报告。

EVE DT 在北京时间 18:55 提醒，19:00 起按配置检测当天开服状态。原目标 UMO 和去重状态保留。

军团 KB 使用 zKillboard R2Z2 实时流，首次启动从最新序号开始。`/subkb` 在 OneBot 仍推送至用户私聊，
在官方 QQ/KOOK 推送到执行指令的群、频道或私聊；`/suballkb` 在群或频道中订阅联盟通知。
订阅按平台、机器人实例、消息类型和原生会话 ID 隔离，重复执行取消。KOOK 优先发送卡片，
其他平台优先发送可用的战报图片；发送失败时可降级为文字。KB 待发消息及回执持久化，失败退避重试。
官方 QQ 的主动发送仍受平台权限和额度限制，机器人不会绕过这些限制。

## 目录结构

```text
.
├── main.py                      # AstrBot 命令入口、初始化、卸载
├── metadata.yaml                # 保持原插件标识
├── _conf_schema.json            # 查询与缓存配置
├── plugin/
│   ├── application.py           # 集中装配功能与共享依赖
│   ├── core/
│   │   ├── config.py            # 从 schema 读取默认值、校验与快照
│   │   ├── feature.py           # 监控功能的共享依赖
│   │   ├── notifications.py     # 通用通知接口与目标协议
│   │   ├── runtime.py           # 统一后台任务生命周期
│   │   └── storage.py           # SQLite 事务存储与旧 JSON 导入
│   ├── adapters/astrbot/
│   │   ├── handlers/            # 基础、EVE、DKP、KB、订阅与 Agent 命令行为
│   │   ├── commands.py          # 事件读取、结果包装、异常回复
│   │   └── notifications.py     # UMO 跨平台通知适配
│   └── features/
│       ├── gold/                # client.py 数据查询；service.py 查询与监控
│       ├── oil/                 # client.py 数据与格式化；service.py 查询与监控
│       ├── egg/                 # client.py 数据与格式化；service.py 查询与推送
│       └── eve/                 # SDE 名称库、Fuzzwork 行情、Redis 缓存和命令业务
├── tests/                       # 离线测试，无需真实平台或外部 API
├── docs/architecture.md         # 分层约定、扩展方式、已知限制
├── pyproject.toml              # Python 依赖和代码检查配置
├── uv.lock                      # 开发环境依赖锁定
└── requirements.txt             # AstrBot 插件运行依赖
```

## 运行时状态与升级

运行环境需要 Python 3.10+，以及提供 `StarTools.get_data_dir` 的 AstrBot 版本。
插件数据放在 AstrBot 的 `data/plugin_data/yuxuandnf/`，不再向代码目录写入状态：

- `state.sqlite3`：绑定、订阅、Agent 会话、QA、去重状态和 KB 待发队列。
- `eve/eve.db`：EVE SDE 名称与基础资料库，保持原位置。

首次读取某项状态时，先从数据目录同名旧 JSON 导入，再尝试旧插件目录。已存在的 SQLite 记录优先。
旧 JSON 保留但不再更新；不能将这些旧文件视为迁移后的最新备份。维护快照可运行
`uv run python scripts/export_state.py 数据目录 新快照目录`，快照目录必须尚未存在，恢复使用同版本插件。

图片与音乐生成的实现、命令和配置项已删除。旧配置中残留的未知字段不会被加载；
本次代码更新不会修改 AstrBot 外部已保存的配置文件，历史密钥请在部署端自行删除。
旧内部包 `dnf_plugin` 已移除，不保留内部导入兼容层。

## 开发验证

```bash
uv sync --group dev
uv run python -m unittest discover -s tests -v
uv run ruff check .
uv run ruff format --check .
```

测试使用模拟数据与平台替身，不会真实调用行情接口或发送群消息。
发布前仍需在 AstrBot 中完成命令、管理员权限、名称库更新、Redis 和群推送联调。

`/kbinfo` 的战力评估使用 AstrBot 当前会话配置的聊天模型（需要支持 `get_current_chat_provider_id` 和 `llm_generate` 的 AstrBot 版本）。每次有效查询最多调用一次模型，45 秒超时；未配置模型、响应格式错误或调用失败时保留规则评估。模型仅接收这次查询的统计摘要，不携带会话历史。点评包含角色标签、优缺点、结论及招人／对手视角，图片失败时文字回复也保留评估。

四维评分范围为 0–10：火力为 `min(10, 2.5 × log10(累计击杀 + 1))`，生存为 `10 × 击杀 / (击杀 + 损失)`，单兵为 `10 × 单杀 / 击杀`，出勤为 `min(10, 近12个月公开击杀与损失总数 / 12)`；舰队代理分取火力与出勤的平均值，单人代理分使用单兵分。评分由规则计算，模型只生成点评。缺少相关统计时显示“样本不足”；这些分数是公开战绩代理指标，不能代表实际胜率、指挥能力或在线时长。近12个月按 UTC 自然月统计，近期细节最多抽样 400 条 KM。

### 联盟 DKP（v1.17）

发送 `/dkp 个人ID` 绑定联盟网站 `https://www.cs-eve.com/` 提供的 UUID（API 的 `user_id`），发送 `/dkp` 实时查询本月及累计 DKP。支持 `#` 前缀和任意大小写，如 `/DKP`、`#DkP`。绑定以机器人实例和平台账号保存，群聊与私聊复用，不依赖 QQ 绑定；再次发送 ID 可修改自己的绑定。绑定为用户自填，不用于权限认证。

请求 `https://go.cs-eve.com/dkp/rankings/monthly`，年月自动使用北京时间当前月份，以绑定的 `user_id` 匹配个人记录；月榜没有该 ID 时提示暂无记录，不将累计值当作 0。`dkp.token` 配置 Bearer Token（留空读取 `DKP_API_TOKEN`），`dkp.scope_id` 配置联盟管理范围。凭据不写入源码；Token 过期时需要管理员更新。无缓存，每次实时请求。原 `/pap`、`#pap`、`/paprank`、`#paprank` 入口已移除。

### 军团 DKP 月榜（v1.20）

发送 `/dkprank` 或 `#dkprank` 查询 Infinite Stars Consortium 军团本月排行，无需绑定个人 ID。指令忽略大小写，支持 `/DKPRANK`。按接口 `main_character_corporation` 精确筛选军团，按 `total_dkp` 降序排列，同分并列；以 Markdown 表格展示排名、昵称、本月与累计 DKP。官方 QQ 使用原生 Markdown 发送通道；其他平台保留 Markdown 文本。每页 10 人，发送 `/dkprank 2` 翻页。年月按北京时间自动切换，每次实时请求联盟月榜接口。
