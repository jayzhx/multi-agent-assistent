# 产品 Excel 导入接口

## 管理后台操作

入口：管理后台左侧“业务与内容 → 产品管理”，页面为 `/admin/products`，管理概览也提供入口。

1. 按需下载页面提供的产品模板，选择填写好的 `.xlsx` 文件。
2. 点击“开始预校验”，查看航班、酒店、租车数量、预计新增/更新数及分页明细；错误会显示工作表、Excel 行号、字段和原因。
3. 核对后点击“确认导入”，在弹窗中点击“确认入库”。取消弹窗不会写库。
4. 数据库提交成功后自动同步本批产品向量，展示实际新增/更新数、数据库 ID 和向量同步状态；导入记录分别显示入库状态和向量同步状态。

换文件或提交失败后旧预校验结果立即失效；入库期间禁用换文件、取消及重复提交。网络或服务错误导致结果不明时，页面提示先核对审计日志，再重新预校验。

## 模板核对结论

原模板 `docs/product/产品导入模版.xlsx` 与当前 PostgreSQL 的 `products`、`flight_products`、`hotel_products`、`car_products` 字段对应，无需新增列或修改数据库结构。

已用 `docs/product/广州采集_20261202/广州_产品导入资料_同程携程_20261202_已校验.xlsx` 在自动创建并清理的隔离数据库中实际导入并逐字段回读：航班 9 条、酒店 23 条、租车 9 条，共 41 条。核对金额、原生布尔值、跨日航班及其时区、酒店日期、明细关联和完整 `attributes`。

广州文件全部为 `active=FALSE`，导入后仍停用。`review_status`、报价来源、费用说明、成人儿童人数限制等原样保留在 `attributes` 中。能入库不表示已经审核上架，也不代表有实时库存。

广州旅游资料 Markdown 继续通过已有的 `POST /admin/knowledge/{knowledge_id}/documents` 上传，传入 `city=广州`，不经产品 Excel 接口处理。

## 请求约定

`POST /admin/products/import?filename=guangzhou.xlsx&dry_run=true`

- 权限：管理员登录 Cookie `auth_token`；未登录返回 401，普通用户返回 403。
- 请求体：完整 `.xlsx` 的原始二进制，不是 JSON、服务器文件路径或 multipart 表单。
- Content-Type：`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`；也可使用 `application/octet-stream`。
- `filename`：必填，最长 255 字符，扩展名为 `.xlsx`；只用于格式判断和审计，不作为服务器磁盘路径。
- `dry_run`：默认 `true`，仅解析文件、检查数据库冲突并返回预计新增/更新数，不写产品或审计。正式提交必须显式传 `false`。
- 限制：文件最大 20 MB、解压总大小最大 100 MB、单批最多 5000 条产品、每张产品表最多 64 列。公式和 Excel 错误值须先转换为核对过的静态值。

先用 `dry_run=true` 预校验，确认结果后以同一文件和 `dry_run=false` 提交。正式提交会在事务内重新查冲突；预览不会预留编码。

前端调用同源代理 `/api/admin/products/import`。后端 Swagger 已声明二进制文件请求体，可选择文件测试。

## 工作表和字段映射

三张产品表必须存在，允许某张只有表头。按列名映射，列顺序可调整。缺列、重名列、未知列和未知工作表均报错，避免漏字段。“待补充资料”和“导入说明”不作为产品导入，其名称返回在 `ignored_sheets` 中。

公共六列写入 `products`：

| Excel 列 | 约束与处理 |
| --- | --- |
| `product_code` | 必填，最长 100 字符，去首尾空白，必须大写；全文件唯一，作为新增/更新业务键 |
| `product_type` | 与工作表一致，为 `flight`、`hotel`、`car`；已有编码不能改变类型 |
| `name` | 必填，去首尾空白，最长 200 字符 |
| `price` | 人民币元，以 Decimal 写入 `numeric(12,2)`；非负，最多两位有效小数，不转换成分或静默四舍五入 |
| `active` | 必填，支持原生布尔值和 TRUE/FALSE、1/0；正确保留 FALSE |
| `attributes` | 留空为 `{}`，否则必须为 JSON 对象；校验后以 JSON 原文写入 JSONB，保留高精度数字、来源及嵌套结构，拦截空字符和无效 Unicode |

其余列写入对应明细：

| 工作表 | 字段与规则 |
| --- | --- |
| `flight_products` | `flight_no` 最长 20；`departure_airport`、`arrival_airport` 为不同的三位大写机场码；`scheduled_departure`、`scheduled_arrival` 必填，支持 ISO 和 Excel 日期时间，无时区时按北京时间 `+08:00` 解释，到达必须晚于出发，跨日须填次日日期 |
| `hotel_products` | `location` 最长 200、`room_type` 最长 100，均必填；`checkin_date`、`checkout_date` 同填或同空，退房晚于入住；`max_guests` 为正整数，留空默认 2 |
| `car_products` | `location` 最长 200、`vehicle_class` 最长 100，均必填；`seat_count` 可留空，填写时为正整数 |

先获取或创建 `products.id`，再将其写入明细表 `product_id`。明细表自身的 `id` 由数据库生成，不假定与 `products.id` 相同。

## 更新及事务

- 新编码创建主表及明细；已有同类型编码更新名称、价格、启停状态、完整 `attributes` 及明细，保留原主表和明细 ID。
- `attributes` 按 Excel 的完整对象替换，不与旧对象合并；更新文件须包含仍需保留的属性。
- 重复提交不重复新增，已有编码计为 `updated`，即使内容与前次相同。
- 文件内编码重复、同一航班号和起飞时间重复会报错。航班号和起飞时间已被另一个编码占用时返回 409，不自动改码或合并。
- 一个 PostgreSQL 事务写入全部主表、明细及一条 `import_products` 审计；任何一行失败均整批回滚，不跳过坏行。
- 正式导入批次使用事务级锁串行处理，提交时重查冲突，数据库唯一约束负责最终并发保护。
- 不修改已有订单的金额、联系人及产品快照。

正式导入在 PostgreSQL 事务提交后自动同步本批产品到 Qdrant：已启用的航班、酒店和租车分别进入 `flights_collection`、`hotels_collection`、`car_rentals_collection`；停用产品不向量化，并清理其已有索引。产品启停状态完全按文件保留，不会自动把待审核产品上架。集合不存在时自动创建，维度与 `EMBEDDING_MODEL` 一致；维度冲突时明确报同步失败，不删除或重建整个集合。

索引包含产品 ID、产品编码和分块正文；同一产品及分块使用稳定点 ID，重复导入会更新索引并清理多余旧块，不重复新增，也不影响其他产品、FAQ 或旅游资料集合。生成嵌入前分块，每次最多发送 10 段文本。查询仍由向量库召回产品 ID，再回 PostgreSQL 核对启停、价格及订单占用等业务信息。

预校验不调用向量服务、不建集合、不写索引。正式入库与向量服务不构成跨系统事务：接口的 `vector_sync` 为 `completed` 时带 `indexed`（启用产品数）和 `removed`（停用清理产品数）；向量服务失败时产品仍已入库，返回 `vector_sync.status=failed` 和明确警告，审计记录同步保留该状态。重新预校验并导入同一文件即可重试，已有产品 ID 保持不变。进程在同步前中断时，导入记录保留 `pending`，也可通过同一文件重导恢复。

既有导入批次不会因代码升级自动补索引；需重新导入原文件。若原文件为 `active=FALSE`，应审核后把需要开放的产品改为 `TRUE` 再导入；保持停用时不会生成可检索产品。

## 响应

新库预校验广州资料时，汇总格式如下；实际响应的 `items` 包含全部产品：

```json
{
  "valid": true,
  "dry_run": true,
  "summary": {
    "total": 41, "created": 41, "updated": 0,
    "by_type": { "flight": 9, "hotel": 23, "car": 9 }
  },
  "items": [
    {
      "sheet": "flight_products", "row": 2,
      "product_code": "GZ-FLIGHT-EXAMPLE", "product_type": "flight",
      "product_id": null, "action": "created"
    }
  ],
  "ignored_sheets": ["待补充资料", "导入说明"],
  "warnings": ["41 条产品为停用状态，导入后不会作为在售产品提供。"]
}
```

示例编码仅用于展示格式。预校验中新增产品的 `product_id` 为 `null`，正式导入返回真实 ID。已有编码会计为预计更新。

422 表示工作簿或字段校验失败，409 表示与当前库冲突，定位格式一致：

```json
{
  "detail": {
    "message": "产品导入校验未通过，整批未写入。",
    "error_count": 1,
    "errors": [
      { "sheet": "hotel_products", "row": 8, "field": "price", "message": "价格校验错误的具体原因" }
    ]
  }
}
```

行号对应 Excel 原始行号，表头为第 1 行。`__sheet__`、`__header__`、`__row__` 分别表示工作表、表头及跨字段校验。返回前 100 个错误，`error_count` 为收集到的总数。空文件、坏文件或错误扩展名返回 400，超限返回 413；所有失败均不表示部分导入成功。

## 调用和测试

项目根目录下，通过 PowerShell 的 `curl.exe` 发起预校验；替换管理员 Cookie 占位值：

```powershell
curl.exe --request POST `
  "http://localhost:8001/admin/products/import?filename=guangzhou.xlsx&dry_run=true" `
  --header "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" `
  --cookie "auth_token=<管理员登录Cookie>" `
  --data-binary "@docs/product/广州采集_20261202/广州_产品导入资料_同程携程_20261202_已校验.xlsx"
```

正式提交时仅把 `dry_run=true` 改为 `dry_run=false`。回归测试命令：

```powershell
.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests backend.app.tests.test_product_import
```

测试自动创建并清理隔离数据库。实际广州文件存在时执行完整入库与逐字段回读；CI 未提供该本地文件时只跳过该项，其余测试仍运行。
