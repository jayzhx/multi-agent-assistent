# 生产部署

用户端入口为 `https://travel.jayzhx.site`，管理后台为同一前端的 `/admin` 页面。
现有 OpenResty 转发至 `127.0.0.1:8150`；后端只通过容器网络访问。

## 环境准备

复用 `devflow-postgres_default` 和 `qdrant_default` 两个现有 Docker 网络。
在仓库根目录创建权限为 `600` 的 `.env.production`，填写服务端环境变量：

- `DATABASE_HOST=devflow-postgres`，数据库为 `multi_agent`。
- `QDRANT_URL=http://qdrant:6333`，并填写现有 `QDRANT_KEY`。
- 填写对话、Embedding、地图及其他已启用集成的凭据。
- 设置 `FRONTEND_ORIGINS=https://travel.jayzhx.site`、`LOG_LEVEL=INFO`。
- 为 `AUTH_SIGNING_KEY` 配置独立随机密钥，生产登录不使用开发默认签名。
- 保留原有管理凭据加密密钥；更换密钥前必须迁移已有加密数据。

首次启动前备份现有数据库并验证结构；部署不需要重建已有向量集合。
生产凭据不进入 Git、构建上下文或镜像。

## 构建与启动

```bash
docker-compose -f compose.production.yml config --quiet
DOCKER_BUILDKIT=0 docker-compose -f compose.production.yml build backend
DOCKER_BUILDKIT=0 docker-compose -f compose.production.yml build frontend
docker-compose -f compose.production.yml up -d
```

启用飞书审批长连接时，额外启动复用后端镜像的监听服务：

```bash
docker-compose -f compose.production.yml --profile feishu up -d
```

若服务器无法访问 Docker Hub，可通过 `PYTHON_IMAGE`、`NODE_IMAGE` 环境变量指定可访问的镜像源。
当前服务器已在根目录 `.env` 中记录本次验证通过的镜像源与摘要，后续构建会沿用。
内存较小的服务器应逐个构建服务。

## OpenResty 与验证

在现有站点的代理 location 中设置：

```nginx
proxy_buffering off;
proxy_cache off;
proxy_read_timeout 300s;
proxy_send_timeout 300s;
client_max_body_size 25m;
```

修改后先运行容器内的 `nginx -t`，通过后 reload。
验证首页、`/admin`、`/api/`、登录、鉴权、流式聊天及已启用的集成。
已有账号和管理员权限沿用数据库中的配置。
