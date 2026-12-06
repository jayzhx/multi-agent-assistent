# 美团交通、酒店查询及本地模拟订单实施记录

## 目标与约束

实现用户已确认的美团查询、卡片和聊天共用选择、多乘客交通、多间酒店、审批快照及本地模拟订单闭环。中文注释，英文变量，最小化修改；保留 update_flight 等图节点和旧配置 ID。凭据只保存在被忽略的服务端配置。真实外部请求仅查询，不付款、出票或远端预订。

## 任务与接口

### Task 1: 数据结构与订单服务

负责数据库初始化、增量迁移、表校验、order_service、订单服务回归。增加 train_products/train_orders、orders.booking_snapshot、flight_orders.passengers/cabin_class/unit_price。产品和订单类型增加 train。保留旧调用位置参数。

订单服务新参数：create_flight_order(..., *, passengers=None, booking_snapshot=None)；create_hotel_order(..., *, room_count=1, adult_count=1, child_count=0, guest_names=None, booking_snapshot=None)；create_train_order(train_id, passenger_id, idempotency_key=None, *, passengers=None, booking_snapshot=None)。修改服务同样接受对应可选参数和 booking_snapshot。取消火车须更新 ticket_status。旧航班订单回填乘客列表和单价。

带来源的订单必须调用 services.travel_quotes.validate_booking_snapshot(snapshot, user_id=..., product_type=..., product_id=...)，其返回原字典或抛 ValueError。快照字段包含 source=meituan、is_simulated=true、user_id、product_type、product_id、unit_price/total_amount（元字符串）、service_start_at/service_end_at（带时区 ISO）、passengers（姓名数组）、酒店的 checkin_date/checkout_date/room_count/adult_count/child_count/guest_names 和 cabin_class/seat_type。订单使用快照金额，不读可变产品价格；产品 attributes.source=meituan 时没有有效快照必须拒绝。旧本地产品保留现有逻辑；美团酒店跳过单产品日期互斥。

### Task 2: 查询、选择与图审批集成

MeituanTravelClient 用参数数组运行已安装 Node CLI，输出文本规范化为 SearchResults。SearchResults 字段：search_id/product_type/source/queried_at/expires_at/raw_text/query/candidates。Candidate 字段：candidate_id/product_type/title/source_url/raw_price/price/price_basis/bookable/blocking_reasons/details；价格用字符串。details 使用产品现行字段名；酒店包含 hotel_name/location/room_type/checkin_date/checkout_date/rate_plan；火车使用 train_no/train_type/departure_station/arrival_station/scheduled_departure/scheduled_arrival/seat_type。

State 增加 travel_searches 字典、booking_drafts 字典，借助 ToolMessage.artifact 在运行时传递并持久化。TravelSelectionService 供工具和结构化卡片共用；返回 BookingDraft：draft_id/revision/product_type/product_id/search_id/candidate_id/title/details/missing_fields/ready/total_amount/booking_snapshot。候选默认有效期 900 秒。bookable=false 不得提交；签名快照只在服务端生成；提交前重查服务端草稿，验证 revision，按现有图敏感节点产生审批。改日期、舱席、房型或影响报价人数须重查。

ChatMessage 保留 message，增加可选 booking_action：type 为 select/update_draft/submit，配套 search_id/candidate_id/draft_id/revision/details。SSE 新增 travel_results(result_set)、booking_draft(draft) 事件；HistoryItem 新增 result_sets 和 booking_drafts 数组，复用 response_trace 保存。卡片按钮与聊天 prepare_travel_booking 工具调用同一个选择服务。订单页变更支持 new_train_id、draft_id、乘客和房间数。审批摘要由签名快照生成。旧配置一次升级，保留管理员设置。

### Task 3: 前端

只修改 frontend：扩展上述类型、SSE 解析、历史恢复、卡片和草稿表单、交通入口文案、火车筛选与订单明细和变更表单。沿用现有样式和组件。通过 booking_action 调用现有 /chat/stream；价格不从客户端发送。卡片显示来源、查询时间、阻断原因，酒店未选房型时提供查看房型。草稿支持多乘客、酒店日期/房间/人数/姓名，先保存信息，再提交审批。卡片和表单支持键盘、明确标签、处理中禁用及错误反馈。

### Task 4: 验证与复核

新增解析/过期/隔离/金额/幂等/审批/历史持久化测试；后端统一 run_tests 隔离数据库；前端 typecheck/test/build；三类真实 CLI 查询只读联调。更新 README/.env.example。完整审查变更和用户要求，记录未通过项。

## 共享裁定

- 快照金额 Decimal；签名验证不限制审批后的时间，候选过期只在提交之前校验。
- 交通首版同班次同舱席、相同成人单价，多人全单改签/取消；儿童差价未知时拒绝推算。
- 上游原文中的脱敏价、起价或同一项矛盾价格不推算；无数据时不伪装成实时结果。
- 不扩大到火车 Excel 导入和向量检索，不重命名已有图节点。
