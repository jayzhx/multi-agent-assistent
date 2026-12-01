# 前端页面与后端接口对接清单

日期：2026-11-30。现有接口基于运行中的 OpenAPI 与 backend/app/api/main.py；建议接口均未实现。本轮仅实现前端，不修改后端与数据库。

## 1. 现有页面—接口—支持情况

浏览器统一请求 `/api` 前缀，Next.js rewrite 到下列后端路径。保留 `credentials: "include"`，不读取 HttpOnly Cookie，不另存鉴权令牌。

| 页面/功能 | 后端接口 | 请求/关键响应 | 支持情况 |
| --- | --- | --- | --- |
| 注册 | POST /auth/register | {username,password,passenger_id?} → {user} 并设置 Cookie | 已有；passenger_id 选填，密码至少六位 |
| 登录 | POST /auth/login | {username,password} → {user} 并设置 Cookie | 已有；失败 401，{error} |
| 恢复登录 | GET /auth/me | {authenticated,user?} | 已有；未登录仍可返回 200 + authenticated:false |
| 退出 | POST /auth/logout | {success:true}，删除 Cookie | 已有 |
| 当前会话与历史 | GET /session | {session_id,user,chat_history,approvals_enabled} | 已有；历史为 user_message/ai_response 成对记录 |
| 会话列表 | GET /sessions | {sessions,active_session_id}；条目含 session_id,title,message_count,updated_at | 已有；只当前用户 |
| 新建会话 | POST /sessions | {session_id,chat_history,approvals_enabled} | 已有；响应设置当前会话 Cookie，不一定返回 user |
| 切换会话 | POST /sessions/{session_id}/activate | 同新建会话 | 已有；校验归属，失败 404 |
| 四类服务与政策问答 | POST /chat | {message} → {response} | 已有；完整 JSON，无逐字流式与可靠细分进度 |
| 当前会话待确认 | GET /pending-action | {pending_action:null或对象,enabled?,message?} | 已有；对象含 tool_calls,timestamp,approval_summary,approval_details |
| 批准/拒绝 | POST /approve-action、/reject-action | 无必须请求体 → {response}，功能关闭可返回 {enabled:false,response} | 已有；文字响应不等于结构化业务成功 |
| 执行记录 | GET /operation-log | {operation_log:[{type,title,content,timestamp}]} | 已有；当前会话最近 20 条，不是全平台审计 |
| 我的订单 | GET /orders?status=&order_type=&page=1&page_size=10 | {orders,pagination:{total,page,page_size}} | 已有；当前用户；page_size 最大 50 |
| 订单详情 | GET /orders/{order_id} | {order:{业务字段,detail,segments,passengers,status_history,supplier_attempts}} | 已有；归属校验，失败 404 |
| 取消申请 | POST /orders/{order_id}/cancel-request | 无必须请求体 → {pending_action,action_id,feishu_instance_code} | 已有；创建待确认，不等于已取消 |
| 改签申请 | POST /orders/{order_id}/update-request | 航班 {new_flight_id} | 已有；缺少独立候选航班查询接口 |
| 酒店/租车改期 | 同上 | {start_date,end_date}，ISO 日期 | 已有；服务端执行最终业务校验 |
| 本地游变更 | 同上 | {start_date,participant_count} | 已有 |
| 失败订单重试 | POST /orders/{order_id}/retry-request | 无必须请求体 → 待确认响应 | 已有；只有 failed 可申请 |
| 飞书配置状态 | GET /feishu/config-status | {enabled,missing,token_valid,contact_access,approval_definition_access,required_scopes} | 已有；不返回密钥，不代表具体审批状态 |
| 飞书事件 | POST /feishu/events | 飞书事件/挑战数据 → 处理结果 | 后端集成入口，用户前端不调用 |
| 已知飞书实例同步 | POST /feishu/approvals/{instance_code}/sync | {status,response} | 已有；本轮不增加手填实例编码的用户操作 |
| 八类管理模块与管理员鉴权 | 无 | — | 待补充；不能以用户端接口替代 |

订单主要类型：flight/hotel/car/trip。现有业务状态至少有 pending/processing/confirmed/cancelled/failed；前端中文映射需为未知值提供“未知状态”，保留原始值在技术详情而非误标成功。金额以整数 minor 为来源，状态历史和供应商执行来自详情响应。

## 2. 管理 API 通用建议

以下为建议契约，尚未存在。后端应独立进行管理员身份、权限与数据范围校验；前端隐藏菜单只改善体验。

- 路径前缀 `/admin`，浏览器调用时仍加 `/api`。
- 复用现有 HttpOnly Cookie 身份会话，增加服务端管理员授权依赖；不在前端通过用户名推断管理员。
- 建议 GET /admin/me → {user:{id,username},roles:["admin"],permissions:["users:read",...]}；未登录 401，非管理员 403。管理员身份来源和初始化方式由后端设计，本轮不扩权。
- 列表统一请求 q、page、page_size 与模块筛选；响应 {items:[],pagination:{total,page,page_size}}。
- 资源详情 {item:{...}}；同步写操作返回 {item:{...}} 或 {success:true}，仅在操作已真实完成时使用 success。
- 异步任务返回 202 + {job:{id,status:"queued"}}，GET /admin/jobs/{id} → {job:{id,status,progress?,error?,result?}}。progress 仅在有可观测依据时返回。
- 错误统一 {error:{code,message,fields?,request_id?}}，使用 400/401/403/404/409/422/502 等准确状态；前端同时兼容既有 {error:string}、{detail:string|array}。
- 更新配置建议携带 version 做并发冲突检测；409 提示重载，不静默覆盖他人配置。
- 所有凭据响应只返回 configured/masked，不返回原文；凭据更新字段为空表示保持，删除凭据使用显式 clear_secret:true。
- 删除、执行测试、启停、审批规则与角色变更均由后端记录操作者、时间、对象和结果。

## 3. 知识库

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/knowledge-bases | q,status,page,page_size | 列表；item:{id,name,description,document_count,status,updated_at,agent_ids} |
| POST /admin/knowledge-bases | {name,description} | {item:知识库} |
| GET/PATCH/DELETE /admin/knowledge-bases/{id} | PATCH:{name,description,version} | 详情/更新资源/删除结果 |
| GET /admin/knowledge-bases/{id}/documents | status,page,page_size | 文档列表；item:{id,name,mime_type,size,parse_status,index_status,error,updated_at} |
| POST /admin/knowledge-bases/{id}/documents | multipart/form-data:file | 202 {item:文档,job:任务} |
| DELETE /admin/knowledge-bases/{id}/documents/{document_id} | 无 | {success:true} |
| POST /admin/knowledge-bases/{id}/documents/{document_id}/retry | {stage:"parse"或"index"} | 202 {job} |
| POST /admin/knowledge-bases/{id}/search-test | {query,top_k:5} | {hits:[{document_id,title,content,score,source}],elapsed_ms} |
| PUT /admin/knowledge-bases/{id}/agents | {agent_ids:[]} | {item:知识库} |

## 4. 用户

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/users | q,status,role,page,page_size | 列表；item:{id,username,passenger_id,status,roles,created_at} |
| GET /admin/users/{id} | 无 | {item:用户详情} |
| PATCH /admin/users/{id}/status | {status:"active"或"disabled",reason,version} | {item:用户} |
| PUT /admin/users/{id}/roles | {roles:[],reason,version} | {item:用户} |
| GET /admin/users/{id}/orders | order_type,status,page,page_size | 用户关联订单列表 |
| GET /admin/roles | 无 | {items:[{id,name,description,permissions}]} |

后端负责禁用后的会话失效、角色变更合法性等业务，前端不自行实现权限规则。

## 5. 全平台订单

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/orders | q,user_id,order_type,status,date_from,date_to,page,page_size | 列表；现有订单摘要加 user:{id,username} |
| GET /admin/orders/{id} | 无 | {item:现有业务详情 + user + change_requests[]} |
| GET /admin/orders/{id}/changes | page,page_size | {items:[{id,type,summary,status,requested_by,created_at,approval_status}],pagination} |
| POST /admin/orders/{id}/cancel-request | {reason} | {item:变更申请} |
| POST /admin/orders/{id}/update-request | {reason,changes:{start_date?,end_date?,new_flight_id?,participant_count?}} | {item:变更申请} |
| POST /admin/orders/{id}/retry-request | {reason} | {item:变更申请} |

管理操作是否仍需用户确认或飞书审批由后端定义；不绕过已有敏感操作规则。详情中的 supplier_attempts 沿用 operation,status,error_message,created_at,completed_at；如需供应商原始响应，后端须进行数据脱敏和额外授权。

## 6. 工具

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/tools | q,source:"builtin"或"mcp",enabled,page,page_size | 列表；item:{id,name,description,source,mcp_service_id?,enabled,agent_ids,approval_policy} |
| GET /admin/tools/{id} | 无 | {item:摘要 + input_schema,output_schema?,version} |
| PATCH /admin/tools/{id} | {enabled,description?,version} | {item:工具} |
| PUT /admin/tools/{id}/agents | {agent_ids:[]} | {item:工具} |
| PUT /admin/tools/{id}/approval-policy | {mode:"always"或"sensitive"或"never",reason,version} | {item:工具} |
| POST /admin/tools/{id}/test | {arguments:{...},dry_run:true} | {result,status,elapsed_ms,requires_approval} 或 202 {job} |
| GET /admin/tools/{id}/calls | status,date_from,date_to,page,page_size | 列表；item:{id,agent_id,status,duration_ms,created_at,error_summary?} |
| GET /admin/tools/{id}/calls/{call_id} | 无 | {item:调用记录 + 脱敏输入输出} |

不提供任意代码创建接口。内置工具由后端接入；MCP 工具由服务发现同步。调用测试在服务端执行并遵守权限和审批，dry_run 由后端确认支持，前端不承诺真实工具一定没有副作用。

## 7. MCP

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/mcp-services | q,enabled,status,page,page_size | 列表；item:{id,name,transport,url,enabled,status,tool_count,last_checked_at,last_error?} |
| GET /admin/mcp-services/{id} | 无 | {item:摘要 + auth:{type,configured,masked},version} |
| POST /admin/mcp-services | {name,transport,url,auth:{type,token?,headers?},enabled} | {item:服务} |
| PATCH /admin/mcp-services/{id} | {name?,url?,auth?,enabled?,version} | {item:服务} |
| DELETE /admin/mcp-services/{id} | 无 | {success:true} |
| POST /admin/mcp-services/{id}/test | 无 | {status,latency_ms,error?} |
| POST /admin/mcp-services/{id}/discover | 无 | {tools:[{name,description,input_schema}],discovered_at} |
| POST /admin/mcp-services/{id}/sync | {tool_names?:[]} | 202 {job}，结果含 added,updated,removed |

连接和凭据均由后端处理。前端不直接连接 MCP 服务，不提供浏览器 shell 或任意脚本执行。

## 8. 智能体

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/agents | q,kind,enabled,page,page_size | 列表；item:{id,name,kind:"primary"或"specialist",description,enabled,model_id} |
| GET /admin/agents/{id} | 无 | {item:摘要 + prompt,knowledge_base_ids,tool_ids,version} |
| PATCH /admin/agents/{id} | {name?,description?,prompt?,model_id?,knowledge_base_ids?,tool_ids?,enabled?,version} | {item:智能体} |
| GET /admin/models | enabled | {items:[{id,name,provider_id,enabled}]} |

智能体拓扑及主助手约束由后端控制；不在本轮额外设计随意创建可执行业务子系统。

## 9. 系统配置

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/settings/models | 无 | {items:[{id,name,base_url,models,enabled,credential:{configured,masked},version}]} |
| PUT /admin/settings/models/{id} | {name,base_url,models,enabled,api_key?,clear_secret?,version} | {item:脱敏配置} |
| POST /admin/settings/models/{id}/test | 无 | {status,latency_ms,error?} |
| GET /admin/settings/feishu | 无 | {item:{enabled,app_id,approval_code,applicant_user_id,form_field_id,secret:{configured,masked},version}} |
| PUT /admin/settings/feishu | {enabled,app_id,approval_code,applicant_user_id,form_field_id,app_secret?,clear_secret?,version} | {item:脱敏配置} |
| POST /admin/settings/feishu/test | 无 | {status,checks:[{name,status,message}]} |
| GET /admin/settings/integrations | 无 | {items:[{id,name,enabled,status,credential:{configured,masked},version}]} |
| PUT /admin/settings/integrations/{id} | {enabled,config,secret?,clear_secret?,version} | {item:脱敏配置} |

不复用普通用户 config-status 作为完整配置编辑 API。管理页面可展示字段结构，后端未实现时不假填凭据掩码、不显示保存成功。

## 10. 审计

| 建议接口 | 请求 | 响应 |
| --- | --- | --- |
| GET /admin/audit-events | q,actor_id,category,target_type,result,date_from,date_to,page,page_size | 列表；item:{id,actor,category,action,target_type,target_id,result,summary,created_at} |
| GET /admin/audit-events/{id} | 无 | {item:摘要 + request_id,changes:{before,after},error?,context} |

category 建议覆盖 configuration/order/approval/tool_error；before/after/context 必须脱敏。用户 operation-log 只用于当前会话执行记录，不能冒充审计日志。

## 11. 用户端建议补充接口

这些也不在本轮实现，当前前端必须按现有能力降级。

| 问题 | 建议接口 | 请求/响应 |
| --- | --- | --- |
| 当前待确认接口没有可稳定刷新出的飞书实例状态 | GET /actions?status=&page=&page_size= | 当前用户范围；返回 {items:[{id,session_id,summary,details,status,external_approval:{provider,status,submitted_at?},created_at,execution_result?}],pagination} |
| 批准响应是文字，不能准确区分执行成功/供应商失败 | POST /actions/{id}/approve、/reject | {decision_token?} → {action:{id,status},execution:{status,order_id?,message,error?}}；服务端幂等与归属校验 |
| 改签只接受内部航班 ID | GET /orders/{id}/flight-options?departure_date=&page=&page_size= | {items:[{id,flight_no,departure_airport,arrival_airport,departure_at,arrival_at,amount_minor,currency,available}],pagination}；按当前订单可改签范围查询 |
| Cookie 选择会话造成多标签页互相影响 | POST /sessions/{id}/chat、GET /sessions/{id}/pending-action、GET /sessions/{id}/operation-log | 显式会话寻址、服务端归属校验；新端点保持现有响应兼容 |

现有 /feishu/approvals/{instance_code}/sync 仅有登录依赖，未见具体实例的用户归属校验。本轮不新增面向普通用户的实例编码输入或任意实例同步入口；后台接入前应由后端完善实例归属或管理员授权。这是对接要求，不在本轮修改权限。

## 12. 当前验证记录

- 已读取实时 OpenAPI，GET /docs 为 200。
- 通过现有 Next.js 代理 GET /api/auth/me，得到 authenticated:false。
- 匿名 GET 后端 /orders 得到 401。
- 已完成测试账号注册、登录、身份恢复、退出和会话创建验证；前次已实际联调聊天、数据库供应商酒店预订、审批、改期与取消，本次重新读取订单 482 核对最终取消状态与供应商执行记录。
- 酒店检索仍有索引未初始化的环境限制，管理 API 和管理员权限仍待后端实现。完整验证范围、模拟异常与启动方式见 [delivery.md](delivery.md)。
