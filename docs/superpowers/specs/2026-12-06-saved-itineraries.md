# 我的行程与主动保存

## 已确认的用户需求

- 左侧工作台导航增加“我的行程”。
- “我的行程”的列表与详情使用主内容区域，不出现右侧出行辅助栏及其工具条。
- 出行辅助只属于“出行服务”，保留现有方案生成与路线展示。
- 推荐方案生成后默认未保存，完整结果最下面提供“暂不保存”和“保存到我的行程”。
- 只有主动保存成功的方案才能进入“我的行程”；取消保存、生成失败、重新生成均不能自动新增记录。
- 保存完整方案快照，重新生成不会修改之前保存的内容。保存失败保留结果并允许重试；相同保存请求不重复插入。
- 保存、列表、详情均使用登录账号身份，不能访问其他用户的方案。
- 用户已明确授权：需要新的方案表时直接创建。
- 注释使用中文，变量名使用英文，尽量最小化修改。

## 实现边界

复用现有 FastAPI、PostgreSQL 连接、Next.js 工作台及 TravelPlanResult。不引入新依赖，不改订单、审批、地图和模型生成策略；不增加自动保存、编辑保存内容或删除功能。

## 接口约定

- `POST /travel-planning/saved-plans`：请求 `{save_key: UUID, plan: TravelPlan}`，返回 `{id, created_time, plan}`。相同用户和 save_key 的同一快照幂等，不更新旧方案。
- `GET /travel-planning/saved-plans?page=1&page_size=10`：返回 `{plans: [{id,title,origin,destination,days,traveler_count,total,created_time}], pagination: {page,page_size,total}}`。
- `GET /travel-planning/saved-plans/{id}`：返回 `{id, created_time, plan}`；不属于当前用户时返回 404。
- 用户身份只取现有 Cookie 认证，不接受请求中的 user_id。
- 前端路由 `/itineraries` 和 `/itineraries/[id]`，均不是聊天路由。
- 数据表 `travel.saved_travel_plans`：自增主键、user_id 外键、save_key UUID、plan JSONB 快照、created_time；唯一约束 `(user_id, save_key)` 和用户/保存时间索引。

## 验收

生成不入表；暂不保存不入表；点击保存新增且可刷新回看；重试不重复；重新生成后重新选择保存；旧快照不变；用户隔离；列表/详情无辅助栏；窄屏可用；生成、地图、聊天旧测试继续通过。
