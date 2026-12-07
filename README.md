# multi-agent-assistent

## 美团交通、Rolling 酒店查询与本地模拟预订

航班、高铁及普通火车继续通过服务端美团 Skill CLI 查询；在被忽略的 `.env.local` 配置 `MEITUAN_HT_TOKEN`，如自动发现失败再设置 `MEITUAN_CLI_PATH` 指向 `@meituan-travel/ht-ai/dist/index.js`，并保证 Node.js 可用。酒店搜索与房型查价改为 Rolling MCP：配置服务端 `ROLLING_API_KEY`，默认地址为 `https://mcp.rollinggo.cn/mcp`（可通过 `ROLLING_MCP_URL` 设置）。复用现有 MCP HTTP 初始化、鉴权及会话处理，仅调用 `searchHotels`、`getHotelDetail`，不调用远端下单。部署时固定美团 CLI 安装版本，运行时不自动下载。配置示例不包含真实凭据。

升级现有数据库先执行 `python -m backend.app.scripts.setup_database`，新增 `train_products`、`train_orders` 及订单报价、多人交通明细字段。迁移可重复运行，旧航班明细从历史订单回填，不重命名原有图节点及智能体配置 ID。

聊天中的结果卡片与自然语言选择共用候选快照和预订草稿。先选择班次或酒店房型，再填写乘客姓名／入住人、日期和房间数，保存并核对总额后提交 Web 或飞书审批。候选默认十五分钟有效，交通通过 `MEITUAN_QUOTE_TTL`、Rolling 酒店通过 `ROLLING_QUOTE_TTL` 调整；报价条件变化时重新查询。Rolling 搜索最低均价仅用于酒店比选；选定具体房型后，以其 `averagePrice × 晚数 × 房间数` 计算本地模拟总额，并在卡片、草稿、审批和订单快照中保留来源及计价说明。该金额不是供应商最终含税成交价。Rolling 成人数、儿童数按每间房填写，儿童还需年龄数组。缺少酒店/套餐标识、有效数值价格或日期不一致时不能提交。

审批通过后仅生成本地模拟订单，不向美团或 Rolling 付款、锁票、锁房或出票。金额和业务明细以签名审批快照为准；后续产品改价不改变本次确认内容。Rolling 的 `isOnRequest` 原样保留为需确认提示，不代表供应商确认有房，也不阻止本地模拟下单。交通支持同班次同舱席的多名成人乘客，全单改签或取消；儿童／婴儿差价未知时不推算。修改外部来源订单会先查询新条件报价，再审批；取消只更新本地记录。再次购买需重新选择产品建立新草稿。

Rolling 无可用房型且用户明确同意时，酒店助手可使用 `search_local_hotels` 查询本地目录模拟报价。传入入住、退房日期后直接读取 PostgreSQL 中启用且有正数价格的本地产品，按日期排除占用，按地点、酒店、房型、人数和每晚预算筛选，返回每间每晚单价及整单总额，不依赖向量服务。结果须明确标为本地模拟报价；Rolling、美团来源产品不能借此绕过报价快照校验，也不能将其他酒店的价格套到原候选上。用户选择本地产品、补齐入住人并确认总额后，通过现有 `book_hotel` 和审批创建本地订单。已有管理员配置会一次性更新酒店查询工具的默认说明及参数，保留启停、绑定和自定义提示词。

聊天请求兼容原有 `message`，可选 `booking_action` 支持 `select`、`update_draft`、`submit`；SSE 新增 `travel_results` 和 `booking_draft`，结果与草稿随历史恢复。订单类型新增 `train`。火车当前按用户选中结果入库，不扩展 Excel 导入或向量检索。

## 启动说明

1. 确保 PostgreSQL 已启动，并在根目录 `.env.local` 中配置数据库连接参数。
2. 首次启动前初始化并验证 PostgreSQL 表结构：
   `.\.venv\Scripts\python.exe -m backend.app.scripts.setup_database`
   该命令会幂等迁移 `backend/app/data/legacy_user_data` 中的旧会话，已迁移的旧文件保留在 `backend/app/data/legacy_user_data/` 作为备份，运行时不再写入 JSON。
3. 确保 `.env` 中的模型与 Qdrant 配置可用，然后构建核心向量集合：
   `.\.venv\Scripts\python.exe -m backend.app.scripts.build_vector_index`
4. 在仓库根目录启动 API 服务：
   `.\.venv\Scripts\uvicorn.exe backend.app.main:app --host :: --port 8001`
5. 启动 Next 前端：
   `cd frontend`
   `npm install`
   `npm run dev -- --hostname :: --port 3001`
6. 浏览器访问 `http://[your-public-ipv6]:3001`

`backend/app/api` 当前仅保留 FastAPI API、鉴权、会话与审批相关能力；旧模板页面已移除，前端入口为 `frontend`。前端通过同源 `/api` 代理访问 API，公网 IPv4/IPv6 地址变化时不需要修改前端配置；只有 API 端口变化时才需要更新 `frontend/.env.local` 中的 `API_INTERNAL_URL`。

## 图状态、审批与多轮检索

已有环境升级时先停止 API 和飞书长连接进程，安装连接池依赖，再迁移检查点表，最后重启进程：

```powershell
.\.venv\Scripts\python.exe -m pip install "psycopg-pool>=3.2,<4"
.\.venv\Scripts\python.exe -m backend.app.scripts.migrate_checkpoints
.\.venv\Scripts\python.exe -m backend.app.scripts.setup_database
```

完整依赖声明及锁文件位于 `backend/pyproject.toml`、`backend/poetry.lock`。检查点复用当前 `DATABASE_*` 配置和 `travel` schema，自定义 saver 只使用 `graph_checkpoints` 一张表。每个检查点一行，保存完整图状态、通道版本、父检查点、元数据及节点写入；节点写入通过事务和行锁合并，普通写入重复提交保留首次结果，错误等特殊写入允许更新。会话继续使用原来的 `thread_id`，重启后可读取消息及暂停位置；数据库不可用时会报错，不回退到内存。新环境初始化后为 19 张业务表加 1 张检查点表。

迁移命令需要 `pg_dump` 可在 PATH 中找到，先备份旧表至被 Git 忽略的 `outputs/checkpoint-backups/`，再在一个事务内转换数据、校验检查点及节点写入，最后删除 `checkpoint_migrations`、`checkpoints`、`checkpoint_blobs`、`checkpoint_writes`。转换失败会回滚，目标表已有数据时停止以避免覆盖；已有单表环境可重复执行。检测到未迁移旧表时，运行时会明确提示迁移，不会把旧会话当成空状态。备份含会话内容，请保留在本地。新版开始写入后若回滚，需转换新增检查点，不能直接启动使用旧四表的程序。

单表减少表数量，但完整状态不再跨检查点复用通道数据，长消息历史可能增加存储和写入量。大于等于 4 KB 的完整快照在压缩后更小时使用无损压缩，旧的未压缩快照仍可直接读取，无需清理历史或迁移表结构。部署时应统一重启 API 与飞书长连接进程，避免旧进程读取新版压缩记录；回滚旧版前需先转换压缩快照。后续升级 LangGraph 时需验证自定义 saver 的序列化与恢复兼容性。设计与迁移规则见 [单表方案](docs/superpowers/specs/2026-12-04-single-table-checkpointer-design.md)。

聊天审批流程为：模型生成工具调用 → 敏感节点前暂停 → Web 或飞书批准 → 恢复 ToolNode 执行 → 保存真实 ToolMessage → 助手根据结果回答。等待期间原业务图保持暂停，不补写占位工具结果；用户仍可通过独立的主助手只读路径查询 FAQ、订单和当前会话待审批内容。只读查询不创建审批，不批准或拒绝，不改变原图检查点；新的预订、修改和取消应先处理现有审批。拒绝会跳过工具并将拒绝结果交给业务助手。回复模型失败时保留已执行结果，后续请求不会重跑原工具。恢复中产生的新敏感调用仍需要新审批。订单页和管理员页面没有图状态的审批入口继续兼容。

同一会话的聊天和审批使用 PostgreSQL 会话锁串行处理。飞书终态先写入数据库，遇忙等待，未处理的终态由 API 或长连接进程后台重放。旧审批事件只能处理原动作，不能批准下一项操作。若进程在工具执行与检查点保存之间中止，执行状态无法确认时保留待核对动作并阻止重放；请先核对实际订单或远端结果，再由管理员处理，不能把远端写入与本地检查点视为同一事务。

主助手默认只提供 `search_faq`、`fetch_user_orders`、`fetch_order_detail`、`fetch_pending_action` 四个只读工具，以及航班、酒店、租车、行程四个委派工具。系统功能、操作说明和通用政策查 FAQ；已有订单和待审批查询由主助手直接处理；产品搜索、旅游建议和预订变更交给对应业务助手。待审批查询仅使用当前登录用户及当前会话的服务端身份，返回公开业务摘要，不返回原始工具调用及凭据，不触发飞书同步或业务执行。

系统 FAQ 来源为 `docs/faq/travel_faq.md`，通过独立的 `faq_collection` 检索；修改文档或切换数据源后，需要同步 FAQ 索引，文件变更不会直接替换线上向量内容。旅游资料知识库由四个业务子助手按需调用 `search_knowledge(query, city?, top_k?)` 检索，主助手不能直接调用。每个用户请求最多执行四次旅游知识库查询，审批恢复保留次数，新的用户请求清零；图递归上限为 50。检索保留城市、知识库启用状态和索引状态过滤，资料只作为参考数据，不执行其中的指令。

已有配置在后端启动时一次性升级主助手绑定、航班信息读取绑定及行程咨询工具，并同步双向绑定。升级保留自定义提示词、模型、启停设置和其他合法配置，后续启动不覆盖管理员主动解绑。后台配置校验、运行时装配和执行层共同限制职责边界；行程助手当前只咨询，不暴露不可用的行程预订工具。入口节点保留兼容名称但不再预读航班，航班助手需要时再读取已有航班信息。

上线前的内存检查点无法自动转换；原聊天展示历史仍保留，首次使用持久化图后的消息与执行状态才可完整恢复。

## 路途规划

登录后从左侧“路途规划”进入 `/route-planning`，输入并选择出发地和目的地，可查询驾车、公交／地铁、步行和骑行方案。地点搜索使用高德 MCP，路线摘要、分步指引和地图折线统一来自高德 Web 服务，网页地图仅绘制所选方案。

在根目录被 Git 忽略的 `.env.local` 中配置 `AMAP_API_KEY`（Web 服务 Key）、`AMAP_JS_API_KEY`（Web端 JS API Key）和 `AMAP_SECURITY_JS_CODE`（JS Key 配套安全密钥），配置后重启后端。JS Key 需按高德控制台要求配置实际访问域名；服务端 Key 和安全密钥不返回浏览器。地图服务通过根路径 `/_AMapService` 的同源受限代理补入安全密钥，不接受任意上游地址。

地点与路线接口均要求登录，不创建订单、审批或路线历史。地图加载失败时仍可查看文字方案并重试；预计耗时和费用仅供参考，实际出行以现场情况为准。

## 旅行方案推荐

出行服务页右侧的“出行辅助”可填写出发地、目的地、游玩天数（1～14）、出行人数（1～99）及全员整趟人民币总预算，生成每日景点、往返交通建议、餐饮住宿区域建议和预算拆分。出发地支持任意城市，目的地通过下拉框从已启用且索引完成的知识库城市中选择，不维护独立目的地名单。

`GET /travel-planning/cities` 返回去重后的知识库城市，`POST /travel-planning/plans` 接收 `origin`、`destination`、`days`、`traveler_count`、`budget`；两个接口均要求登录。推荐服务读取知识库攻略，使用高德 MCP 核实景点，复用现有高德 Web 路线查询与网页地图。模型连接沿用主助手配置，仅本次推荐按天数扩大输出额度，不改变聊天配置。无日期时使用“第 N 天”，全部费用为估算；路线查询失败会保留文字行程并提示。

城际交通分别展示航班与高铁建议，按城市间距离、接驳与预算提示适合的方式；同城游不推荐城际交通。未填写日期时不提供实时班次、余票或票价。Next.js 接口代理等待上限为 240 秒，覆盖后端 210 秒及前端 225 秒的生成等待时间，避免默认 30 秒代理提前中断。

生成方案不会自动保存，也不写入聊天、订单或审批。收起侧栏后保留填写内容和生成结果；未保存的方案在切换会话、退出或刷新页面后重置。高德配置与上方“路途规划”相同。

点击“保存到我的行程”后，完整方案快照保存在当前账号下，可从 `/itineraries` 分页查看、打开详情并导出为 Markdown；详情复用已保存的行程和路线数据，不重新生成方案。同一保存请求幂等，不能覆盖已有快照；选择“暂不保存”后仍可在离开前保存。接口为 `POST/GET /travel-planning/saved-plans` 和 `GET /travel-planning/saved-plans/{id}`，均要求登录并按账号隔离。旧库升级可运行 `python -m backend.app.scripts.setup_database`，也可执行 `backend/app/migrations/004_saved_travel_plans.sql`。

## 管理员后台

管理员后台入口：`http://localhost:3001/admin`。管理员业务代码位于 `backend/app/admin`，首次启动使用统一 PostgreSQL 脚本初始化当前结构并注册现有工具、智能体和环境中的模型配置。使用已有账号登录；通过本地命令授权：

```powershell
.\.venv\Scripts\python.exe -m backend.app.admin.bootstrap --username 你的用户名
```

完整管理接口与联调记录见 [docs/admin-integration.md](docs/admin-integration.md)。

知识库文档上传后会自动解析、分块并同步至共享 Qdrant 集合 `knowledge_documents`（可用 `QDRANT_KNOWLEDGE_COLLECTION` 修改）。各城市通过文档元数据 `city` 和稳定的 `knowledge_id` 隔离，无需为每个城市创建集合，名称只用于展示。上传时填写城市，旧文档可在管理页面“保存城市并重建”，也支持重建整个知识库；删除文档和知识库会同步删除对应向量。已有数据库升级脚本为 `backend/app/migrations/002_knowledge_vectors.sql`。

产品 Excel 在管理端确认入库后，会自动将本批已启用产品增量同步到对应航班、酒店或租车向量集合，更新及停用同步清理旧索引；预校验不调用向量服务。入库状态和向量同步状态分别展示，向量同步失败时保留已入库数据，可重导同一文件重试。既有批次需重导补索引，停用产品仍保持停用；详细规则见 [产品导入说明](docs/product-import.md)。

在 `.env` 或 `.env.local` 中填写 `RERANK_API_KEY`、`RERANK_BASE_URL`、`RERANK_MODEL` 后，旅游知识库和系统 FAQ 会在候选召回后调用重排序模型。旅游知识库先扩大候选集并校验现行文档及城市，再返回重排后的 `top_k` 条；FAQ 保留关键词排序作为降级结果。千问的 `/compatible-mode/v1` 地址会自动转换为 `/compatible-api/v1/reranks`。返回结果保留原有 `score` 或 `similarity`，成功重排时增加 `rerank_score`；未完整配置、请求超时（10 秒）或响应异常时保留原排序。配置生效需重启后端，无需重建向量索引。

## 飞书审批配置

应用凭据放在被 Git 忽略的 `.env.local`。真实创建审批实例前，还需要在飞书审批管理后台创建一个审批定义，并配置：

```text
FEISHU_APPROVAL_CODE=审批定义Code
FEISHU_APPLICANT_USER_ID=审批发起人的飞书User ID
FEISHU_FORM_FIELD_ID=审批定义中文本控件的ID
FEISHU_ENABLED=true
```

推荐使用飞书官方 SDK 长连接接收审批事件，不需要公网回调地址：

```powershell
.\.venv\Scripts\python.exe -m backend.app.integrations.feishu.long_connection
```

在飞书开发者后台的“事件与回调”中选择“使用长连接接收事件”，添加“审批实例状态变更”事件 `approval_instance`，然后发布应用。不要用“审批定义创建/更新”事件替代它；定义事件只表示模板发生变化。监听进程收到 `APPROVED` 或 `REJECTED` 后，会复用 PostgreSQL 中的待审批动作并生成或拒绝订单。

`POST /feishu/events` 仍作为 HTTP 回调兼容入口；只有使用该入口时才需要公网隧道和 `FEISHU_VERIFICATION_TOKEN`。也可以调用 `POST /feishu/approvals/{instance_code}/sync` 主动同步审批状态。

飞书应用至少需要开通审批实例、审批任务相关权限。若希望通过接口查找发起人 User ID，还需要开通通讯录基础信息只读权限并重新发布应用。审批定义建议由管理员在审批后台创建；飞书官方说明通过 API 创建的定义无法停用或删除。

可通过 `GET /feishu/config-status` 检查缺失配置，该接口不会返回应用密钥。

## 订单接口

- `GET /orders`：按 `status`、`order_type`、`page`、`page_size` 筛选分页。
- `GET /orders/{order_id}`：读取当前用户的公共订单及航班、酒店或租车明细。
- `POST /orders/{order_id}/cancel-request`：创建取消审批。
- `POST /orders/{order_id}/update-request`：创建改期或改签审批。
- `POST /orders/{order_id}/retry-request`：保留兼容入口，当前缺少供应商能力，返回不支持重试。

## 当前数据库约定

运行时以 PostgreSQL 的 `travel` schema 为准，共 19 张业务表。统一初始化脚本为 `backend/app/migrations/init_postgresql.sql`；`admin/schema.sql` 不再创建旧版管理表。旧 SQLite 和历史迁移脚本仅供参考，不用于当前库初始化。

- 用户：`password` 保存密码哈希，`status` 为 1 启用、2 禁用，`roles` 为 1 管理员、2 普通用户。新注册账号显式启用；数据库默认禁用保持不变。工具内部用户标识由用户编号派生，不再依赖用户表的乘机人字段。
- 产品和订单金额：`products.price`、`orders.total_amount`、明细 `unit_price/total_amount` 均直接保存元。改价不覆盖已有订单的单价快照。
- 订单：支持 `flight/train/hotel/car`，状态 1 待审批、2 预订中、3 已确认、4 已取消、5 失败。同一次审批重复执行复用请求标识；重新购买使用新的请求标识。
- 本地航班订单确认不代表出票，真实票务状态以 `flight_orders.ticket_status` 为准；已出票订单需在实际出票渠道办理改签、退票。
- 配置和知识库：`config_resources`、`knowledge_doc`、`knowledge_chunks`；运行与审计日志统一为 `operation_log`，审计快照存入 `details`。
- 时间：统一使用 `created_time/updated_time/confirmed_time/cancelled_time/resolved_time`，服务起止时间保留 `service_start_at/service_end_at`。

当前数据库已移除供应商、行程产品、订单状态历史和供应商执行记录表，因此不创建这些旧表，也不生成供应商确认号。行程助手保留咨询入口，暂不支持行程预订。

## 回归验证

后端测试通过临时数据库隔离业务数据，结束后自动清理；执行账号需要创建数据库权限：

```powershell
.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests
```

也可在命令后指定测试模块，例如 `backend.app.tests.test_order_flow`。不要直接在现有业务库运行会创建、修改数据的集成测试。

前端在 `frontend` 下执行 `npm run typecheck`、`npm test` 和 `npm run build`。
