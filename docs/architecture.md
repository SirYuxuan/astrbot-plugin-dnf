# 架构与扩展约定（v1.24）

## 依赖方向

```text
main.py（显式 AstrBot 注册、生命周期）
  → adapters/astrbot/handlers（按功能分组的事件适配）
  → PluginApplication（组合根）
  → features/*（业务服务和 HTTP 客户端）
  → core（配置、身份、通知协议、状态存储、订阅和任务运行时）
```

core 不依赖 AstrBot。业务服务只接收状态接口和 NotificationSender，不读取平台 SDK。
`main.py` 的每个处理器使用 `bind_handler` 显式绑定业务函数，先把 `__module__` 设置为插件入口，
再应用 AstrBot filter，保持处理器 ID、指令管理和 Agent 兜底匹配兼容。没有动态扫描、混入类或事件总线。

## 配置模型与重载

`_conf_schema.json` 是字段、类型、默认值和界面说明的唯一来源。`core/config.py` 从 schema 构造
默认快照，并按声明的类型验证 Nacos YAML，不再维护另一份默认值字典。新增配置只修改 schema。
Nacos 连接配置和 API Key/Token 保留本地；远程业务字段覆盖同名本地字段，缺省使用本地快照。

ConfigurationManager 统一负责拉取、校验、缓存、版本比较和重载互斥。功能事件持有操作租约，
更新先等待租约归零、停止旧后台任务，再构造新应用；失败恢复旧任务。Agent 和配装对象保留。
后台任务不会同时存在新旧两份。拉取失败不覆盖当前快照；启动失败时尝试同来源的有效缓存。

## 身份与通知

ActorIdentity 包含平台、机器人实例、原生用户 ID、当前会话与可选的业务 QQ。
NotificationTarget 包含平台、bot_id、消息类型和 recipient_id，可无损转换为 UMO。
QQ 号用于查询业务接口，OpenID/UMO 用于消息路由，不混用，也不在不同实例间共享。

AstrBotNotificationSender 的 `send(target, text, image=..., card=...)` 统一调用
`Context.send_message`。旧 send_group/private/session 方法只作为兼容包装。历史数字 QQ/群号
只能解析到唯一的 OneBot 实例；多个实例不明确时拒绝猜测，绝不转换成官方 QQ OpenID。

- OneBot 的 `/subrat` 仍发送到用户私聊；官方 QQ 等平台须在私聊中订阅，避免把群成员 ID 当成私聊地址。
- OneBot `/subkb` 保留群中订阅、私聊收件；官方 QQ/KOOK 的 `/subkb` 绑定实际执行会话。
- `/suballkb` 绑定群/频道会话，支持官方 QQ 和 KOOK，不再局限于 KOOK。
- Yuxan 限制损失只允许发往指定业务 QQ 的私聊目标，不进入公共群/频道。
- gold/oil/egg/eve_dt 均支持 notify_umo；留空才使用旧版 OneBot notify_group_id。

官方平台的主动发送权限、配额和有效期仍由平台控制，统一发送接口不会绕过平台限制。

## SQLite 状态与迁移

生产使用 SQLiteStateStore，数据保存在插件数据目录 `state.sqlite3`。逻辑状态仍按功能 key 隔离，
值使用 JSON 文档；订阅记录、发送回执和待发队列通过事务 read/modify/write 更新。连接短生命周期，
启用 WAL 和写入等待。数据库错误不会静默替换成空状态。

首次读取 key 时导入原数据目录的 JSON，其次尝试旧插件目录；已有 SQLite 数据优先。
原 JSON 不删除、不回写。迁移幂等，中途失败可以重试。SubscriptionRepository 将 RAT、军团 KB、
KOOK 联盟订阅转换为统一目标，并记录每个来源已迁移，取消的订阅不会在重启后被旧文件恢复。
绑定、Agent 会话映射、QA、去重日期、实时流序列等都继续保留。

KB 消息先写待发队列，再推进流序列。成功后用事务删除待发项并记录回执；失败按 60 秒起步、
最多 1 小时的退避重试。队列达到 2000 项时暂停读取新事件；取消订阅同时清理待发项。
进程重启不丢失队列。消息发送与数据库不是一个分布式事务，发送成功、提交回执前崩溃仍可能重复。

SQLite 支持并发事务写入，但各功能的内存状态和定时任务仍按单应用实例运行，不提供分布式任务选主。
需要维护快照时使用 `scripts/export_state.py 数据目录 新快照目录`，导出不覆盖已有目录。
快照包含敏感绑定信息；恢复应使用同版本插件重新导入。旧 JSON 仅是迁移前备份，不是最新运行数据。

## 后台任务

FeatureRuntime 是后台任务唯一所有者，名称唯一，重复启动不会重复创建任务。
停止时取消并等待所有任务，单个任务失败不会阻止其他任务清理。各功能循环处理异常与退避。
同步 HTTP 通过 asyncio.to_thread 执行；取消协程不能强制终止线程，网络请求依赖自身超时退出。

## 添加功能与验证

1. 在 features 新建服务与客户端，在 handlers 对应模块适配事件。
2. 在 schema 添加配置；在 PluginApplication 显式装配，在 main.py 显式绑定处理器。
3. 新通知使用 NotificationTarget，不让业务服务读取框架或平台 SDK。
4. 状态通过 StateStore；共享订阅及回执通过 SubscriptionRepository 的事务方法更新。
5. 验证解析、权限、发送失败、迁移幂等、跨实例隔离、后台生命周期和热重载。

测试验证逻辑边界和适配器契约，不替代真实 QQ/KOOK 客户端视觉验证及平台主动发送授权。
