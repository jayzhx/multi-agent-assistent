# multi-agent-assistent 功能开发清单

## 1. 使用方式

这份文档不是“先把所有文件建出来”的清单，而是“按功能点逐步开发”的清单。

你后续每一步都按下面方式执行：

1. 明确当前要完成的功能
2. 只补这个功能需要的代码
3. 代码写到对应模块
4. 做最小自测
5. 通过后提交 commit

注意：

- 不要求每一步固定创建几个文件
- 有的功能点可能只改 1 个文件
- 有的功能点可能需要新增 2 到 5 个文件
- 以“功能闭环”作为提交单位，不以“文件数量”作为提交单位

---

## 2. 第一阶段目标

第一阶段只做最小可运行版本，目标如下：

1. 可以通过 CLI 跟模型对话
2. 可以把 FAQ 数据做成向量索引
3. 主助手可以调用 FAQ 检索工具
4. LangGraph 最小工作流可以跑通
5. 至少有一个子助手可以被主助手路由
6. 至少有一个敏感操作支持中断确认

这一阶段先不要做：

- Web 页面
- WooCommerce
- Blog / Forms
- 人工审核
- 复杂 guardrails

---

## 3. 当前目录职责

### `backend/app/`

负责主聊天系统：

- 命令行入口
- LangGraph 图编排
- assistant 定义
- tool 调用
- 会话处理

### `backend/app/rag/`

负责 FAQ 向量化：

- 读取 FAQ 内容
- 文本切块
- embedding 生成
- 写入向量库

### `backend/app/rag/`

负责 FAQ 数据扩展：

- FAQ 来源定义
- 文档解析
- FAQ 更新流程

---

## 4. 按功能点开发

下面就是推荐开发顺序。

---

## 5. 功能点 1：项目基础配置可用

### 目标

让项目具备基础运行环境，至少可以安装依赖、读取环境变量。

### 你要做的内容

1. 建立项目依赖配置
2. 建立环境变量示例文件
3. 建立基础忽略规则

### 代码一般写在哪里

根目录：

- `pyproject.toml`
- `.env.example`
- `.gitignore`

### 这一步建议包含的依赖

- `langgraph`
- `langchain-openai`
- `python-dotenv`
- `qdrant-client`
- `pydantic`

### 完成标准

- 项目依赖可以正常安装
- 本地环境变量文件有示例
- git 不会把无关文件提交上去

### 自测

执行依赖安装命令不报错。

### commit 建议

```bash
git commit -m "chore: add base project config files"
```

---

## 6. 功能点 2：公共配置与日志可用

### 目标

让聊天模块和向量化模块都可以统一读取配置、统一输出日志。

### 你要做的内容

1. 为聊天模块补 `settings` 和 `logger`
2. 为向量化模块补 `settings` 和 `logger`
3. 让后续代码都不直接硬编码配置

### 代码一般写在哪里

聊天模块：

- `backend/app/core/settings.py`
- `backend/app/core/logger.py`

向量化模块：

- `backend/app/rag/app/core/settings.py`
- `backend/app/rag/app/core/logger.py`

### 配置里至少要有

聊天模块：

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`
- `QDRANT_URL`
- `QDRANT_API_KEY`

向量化模块：

- embedding 模型配置
- FAQ 数据路径
- 向量库配置

### 完成标准

- 两个模块都能正常 import 自己的配置和 logger
- 不再需要在业务文件里手写一堆环境变量读取

### 自测

写最小临时测试代码，确认：

- 配置读取成功
- logger 能打印日志

### commit 建议

```bash
git commit -m "feat: add settings and logger modules"
```

---

## 7. 功能点 3：CLI 最小聊天入口可用

### 目标

先有一个“能跑起来”的入口，不依赖 graph，不依赖 tool。

### 你要做的内容

1. 实现命令行启动入口
2. 接入最小模型调用
3. 支持持续输入和退出

### 代码一般写在哪里

- `backend/app/app/main.py`

### 第一版只要做到

1. 输入一句话
2. 调用模型
3. 返回一句回复
4. 输入 `exit` 时退出

### 完成标准

- 本地可以命令行聊天
- 至少连续问 2 到 3 轮不会报错

### 自测

手动运行 CLI：

- 问一个简单问题
- 再问第二个问题
- 输入 `exit`

### commit 建议

```bash
git commit -m "feat: add minimal cli chat entry"
```

---

## 8. 功能点 4：主助手基础能力可用

### 目标

把“直接调模型”升级为“主助手对象”，为后续工具调用做准备。

### 你要做的内容

1. 抽出 assistant 基础封装
2. 定义主助手 prompt
3. 让 CLI 不再直接调用裸模型

### 代码一般写在哪里

- `backend/app/app/services/assistants/assistant_base.py`
- `backend/app/app/services/assistants/primary_assistant.py`

### `assistant_base.py` 负责什么

- 封装 LLM 调用
- 统一 assistant 执行方式
- 作为后续其他 assistant 的基础

### `primary_assistant.py` 负责什么

- 定义主助手系统提示词
- 定义主助手的基础行为
- 先不接复杂工具

### 完成标准

- CLI 改为通过主助手完成回复
- 主助手可以稳定回答普通问题

### 自测

至少测试 3 类问题：

1. 问候语
2. 一般咨询问题
3. 开放式问题

### commit 建议

```bash
git commit -m "feat: add primary assistant foundation"
```

---

## 9. 功能点 5：FAQ 向量化链路打通

### 目标

让 FAQ 数据可以被读取、切块、向量化并写入向量库。

### 你要做的内容

1. 准备 FAQ 原始文本
2. 实现文本切块
3. 实现 embedding 生成
4. 实现向量库写入
5. 提供向量化入口

### 代码一般写在哪里

数据文件：

- `data/faq/faq.md`

向量化入口和核心逻辑：

- `backend/app/scripts/build_vector_index.py`
- `backend/app/rag/app/embeddings/embedding_generator.py`
- `backend/app/rag/app/vectordb/chunkenizer.py`
- `backend/app/rag/vectordb/vectordb.py`

### 每部分应完成什么

#### FAQ 数据

至少准备几条清晰 FAQ，方便后面检索测试。

#### `chunkenizer.py`

完成最小分块逻辑，不追求复杂算法。

#### `embedding_generator.py`

封装 embedding 调用，不要把 embedding 请求散落在业务代码里。

#### `vectordb.py`

至少支持：

- 连接向量库
- 创建 collection
- 写入向量
- 执行检索

#### `main.py`

作为向量化入口脚本，串起整个流程。

### 完成标准

- FAQ 可以写入向量库
- 检索接口可查出相关结果

### 自测

运行向量化脚本后验证：

1. collection 成功创建
2. FAQ 成功写入
3. 手动 query 能返回结果

### commit 建议

```bash
git commit -m "feat: add faq vectorization pipeline"
```

---

## 10. 功能点 6：FAQ 检索工具可用

### 目标

把 FAQ 检索能力从“底层向量检索”包装成“主助手可以调用的 tool”。

### 你要做的内容

1. 在聊天模块封装向量库客户端
2. 实现 FAQ 检索工具函数
3. 让 FAQ 工具可以单独调用测试

### 代码一般写在哪里

- `backend/app/app/services/vectordb/vectordb.py`
- `backend/app/app/services/tools/faq_lookup.py`

### `vectordb.py` 负责什么

- 在聊天模块里复用向量检索能力
- 不让 assistant 直接接触底层向量库细节

### `faq_lookup.py` 负责什么

- 输入用户问题
- 调用向量检索
- 返回 FAQ 结果

### 完成标准

- FAQ 工具可以被单独调用
- 对 FAQ 类问题能返回合理片段

### 自测

单独写一段调用代码验证：

1. 输入 FAQ 问题
2. 返回至少 1 条相关结果

### commit 建议

```bash
git commit -m "feat: add faq retrieval tool"
```

---

## 11. 功能点 7：主助手接入 FAQ 工具

### 目标

让主助手遇到 FAQ 类问题时会优先检索，而不是直接自由生成。

### 你要做的内容

1. 给主助手绑定 FAQ 工具
2. 修改 prompt，明确知识库优先
3. 让主助手基于检索结果回答

### 代码一般写在哪里

优先修改：

- `backend/app/app/services/assistants/primary_assistant.py`

如果有公共辅助逻辑，再加：

- `backend/app/app/services/utils.py`

### 完成标准

- 普通闲聊仍可回答
- FAQ 问题会触发工具调用
- 回答内容能体现检索结果

### 自测

至少测 2 类问题：

1. 非 FAQ 问题
2. FAQ 问题

### commit 建议

```bash
git commit -m "feat: connect primary assistant with faq tool"
```

---

## 12. 功能点 8：LangGraph 最小工作流可用

### 目标

让系统从“主助手直接调用”升级成“最小图编排”。

### 你要做的内容

1. 定义 graph
2. 定义 assistant 节点
3. 定义 tools 节点
4. 实现 assistant -> tools -> assistant 的最小循环

### 代码一般写在哪里

- `backend/app/agents/graph.py`

如有需要：

- `backend/app/core/state.py`

### 第一版 graph 应该只做什么

第一版只保留最小结构：

1. 用户输入进入 assistant
2. assistant 需要时调用 tools
3. tools 返回后继续 assistant
4. 最终结束

### 完成标准

- 普通问题可以直接完成
- FAQ 问题可以通过 graph 触发工具

### 自测

通过 CLI 跑通两类流程：

1. 不需要 tool 的问题
2. 需要 FAQ tool 的问题

### commit 建议

```bash
git commit -m "feat: add minimal langgraph workflow"
```

---

## 13. 功能点 9：聊天处理逻辑抽离

### 目标

把 `main.py` 保持成纯入口文件，不把业务流程都塞进去。

### 你要做的内容

1. 抽离消息处理逻辑
2. 抽离 graph 调用逻辑
3. 让入口文件只保留 CLI 输入输出

### 代码一般写在哪里

- `backend/app/services/chat_service.py`

### 完成标准

- `main.py` 只负责启动和交互
- 处理逻辑集中在 `chat_service.py`

### 自测

运行 CLI，确认行为和上一步一致。

### commit 建议

```bash
git commit -m "refactor: extract chat processing service"
```

---

## 14. 功能点 10：FAQ 扩展能力可用

### 目标

让 FAQ 数据具备“来源定义 -> 文档解析 -> 触发更新”的最小更新能力。

### 你要做的内容

这个功能点建议拆成 3 个连续小功能：

1. FAQ 数据来源抽象
2. FAQ 文档解析
3. FAQ 更新服务

### 代码一般写在哪里

- `backend/app/rag/data_source.py`
- `backend/app/rag/document_parser.py`
- `backend/app/rag/update_service.py`

### 子功能 10.1：FAQ 数据来源抽象

目标：

- 定义 FAQ 可以来自哪里
- 第一版先只支持本地文件

完成标准：

- 可以统一读取 FAQ 数据源定义

commit：

```bash
git commit -m "feat: add faq data source abstraction"
```

### 子功能 10.2：FAQ 文档解析

目标：

- 把原始 FAQ 文件解析成统一文本
- 第一版先支持 markdown 或 txt

完成标准：

- 输入 FAQ 文件，输出统一文本内容

commit：

```bash
git commit -m "feat: add faq document parser"
```

### 子功能 10.3：FAQ 更新服务

目标：

- 把 FAQ 读取、解析、向量化更新串起来

完成标准：

- FAQ 变更后可以通过一个入口触发重建索引

commit：

```bash
git commit -m "feat: add faq update service"
```

### 自测

修改 FAQ 内容后，执行更新流程，再检索确认结果有变化。

---

## 15. 功能点 11：加入第二个 assistant

### 目标

从单助手升级为最小多助手。

### 你要做的内容

1. 增加一个子助手
2. 在 graph 里增加路由
3. 让主助手能把特定问题交给子助手

### 代码一般写在哪里

新增一个 assistant，例如：

- `backend/app/app/services/assistants/faq_assistant.py`
或
- `backend/app/app/services/assistants/booking_assistant.py`

修改：

- `backend/app/agents/graph.py`

### 推荐选择

为了第一版简单，建议优先：

- `faq_assistant.py`

如果你想更贴近原项目，再做：

- `booking_assistant.py`

### 完成标准

- 一般问题仍由主助手处理
- 特定类型问题可以被路由到子助手

### 自测

至少验证两类问题：

1. 主助手直答
2. 主助手路由给子助手

### commit 建议

```bash
git commit -m "feat: add secondary assistant and routing"
```

---

## 16. 功能点 12：敏感操作确认流程可用

### 目标

给系统加上最小“中断 -> 用户确认 -> 继续或拒绝”的能力。

### 你要做的内容

1. 设计一个 mock 敏感操作
2. 在 graph 中增加 interrupt
3. 在 CLI 中增加确认输入逻辑

### 代码一般写在哪里

通常修改：

- `backend/app/agents/graph.py`
- `backend/app/app/main.py`

如有需要新增：

- `backend/app/app/services/tools/confirmable_action.py`

### 第一版建议怎么做

不要直接接真实业务。

先做一个模拟敏感动作，例如：

- 删除 FAQ 记录
- 执行更新操作
- 取消一个 mock 订单

### 完成标准

- 敏感动作不会直接执行
- 会先询问用户是否确认
- 用户确认后继续
- 用户拒绝后返回说明

### 自测

测试两条路径：

1. 用户批准
2. 用户拒绝

### commit 建议

```bash
git commit -m "feat: add interrupt flow for sensitive actions"
```

---

## 17. 功能点 13：补回归测试

### 目标

让后续迭代时不容易把已有能力改坏。

### 你要做的内容

建议分成 3 个测试功能点逐步补：

1. 向量化测试
2. FAQ 工具测试
3. Graph 流程测试

### 代码一般写在哪里

- `tests/test_vectorizer.py`
- `tests/test_faq_lookup.py`
- `tests/test_graph_flow.py`

### 子功能 13.1：向量化测试

要测：

- FAQ 是否能被分块
- 向量化入口是否能执行

commit：

```bash
git commit -m "test: add vectorizer regression coverage"
```

### 子功能 13.2：FAQ 工具测试

要测：

- FAQ 检索工具是否能返回结果

commit：

```bash
git commit -m "test: add faq lookup regression coverage"
```

### 子功能 13.3：Graph 流程测试

要测：

- FAQ 问题是否能走 assistant -> tool -> assistant

commit：

```bash
git commit -m "test: add graph flow regression coverage"
```

---

## 18. 推荐开发顺序

建议就按下面顺序推进：

1. 项目基础配置可用
2. 公共配置与日志可用
3. CLI 最小聊天入口可用
4. 主助手基础能力可用
5. FAQ 向量化链路打通
6. FAQ 检索工具可用
7. 主助手接入 FAQ 工具
8. LangGraph 最小工作流可用
9. 聊天处理逻辑抽离
10. FAQ 数据来源抽象
11. FAQ 文档解析
12. FAQ 更新服务
13. 第二个 assistant 可路由
14. 敏感操作确认流程可用
15. 回归测试补齐

---

## 19. 你现在应该先做什么

现在直接开始前两个功能点：

1. 项目基础配置可用
2. 公共配置与日志可用

做完这两个功能点后，再进入 CLI。

如果你按这个顺序做，整个项目会一直保持“每一步都能运行、每一步都能提交、每一步都知道自己在做什么”的状态。
