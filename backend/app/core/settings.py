from os import environ
from pathlib import Path
from dotenv import load_dotenv

project_root = Path(__file__).resolve().parents[3]
load_dotenv(project_root / ".env")
load_dotenv(project_root / ".env.local", override=True)


class Config:
    # 美团凭据仅供服务端 CLI 使用，候选报价默认保留十五分钟。
    MEITUAN_HT_TOKEN: str = environ.get("MEITUAN_HT_TOKEN", "")
    MEITUAN_CLI_PATH: str = environ.get("MEITUAN_CLI_PATH", "")
    MEITUAN_QUOTE_TTL: int = int(environ.get("MEITUAN_QUOTE_TTL", "900"))
    # Rolling 酒店 MCP 凭据仅保存在服务端，房型报价用于本地模拟订单。
    ROLLING_API_KEY: str = environ.get("ROLLING_API_KEY", "")
    ROLLING_MCP_URL: str = environ.get("ROLLING_MCP_URL", "https://mcp.rollinggo.cn/mcp")
    ROLLING_QUOTE_TTL: int = int(environ.get("ROLLING_QUOTE_TTL", "900"))
    # 高德服务端调用和网页地图分别使用独立凭据。
    AMAP_API_KEY: str = environ.get("AMAP_API_KEY", "")
    AMAP_JS_API_KEY: str = environ.get("AMAP_JS_API_KEY", "")
    AMAP_SECURITY_JS_CODE: str = environ.get("AMAP_SECURITY_JS_CODE", "")

    OPENAI_API_KEY: str = environ.get("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = environ.get("OPENAI_BASE_URL", "")

    # 对话模型配置
    OPENAI_MODEL: str = environ.get("OPENAI_MODEL", "gpt-3.5-turbo")
    GUARDRAIL_MODEL: str = environ.get("GUARDRAIL_MODEL", environ.get("OPENAI_MODEL", "gpt-3.5-turbo"))
    MAX_TOKENS: int = int(environ.get("MAX_TOKENS", "1000"))  # 限制 token 以控制成本
    ENABLE_APPROVALS: bool = environ.get("ENABLE_APPROVALS", "true").lower() == "true"
    FEISHU_APP_ID: str = environ.get("FEISHU_APP_ID", "")
    FEISHU_APP_SECRET: str = environ.get("FEISHU_APP_SECRET", "")
    FEISHU_APPROVAL_CODE: str = environ.get("FEISHU_APPROVAL_CODE", "")
    FEISHU_APPLICANT_USER_ID: str = environ.get("FEISHU_APPLICANT_USER_ID", "")
    FEISHU_APPROVER_USER_ID: str = environ.get("FEISHU_APPROVER_USER_ID", "")
    FEISHU_FORM_FIELD_ID: str = environ.get("FEISHU_FORM_FIELD_ID", "")
    FEISHU_VERIFICATION_TOKEN: str = environ.get("FEISHU_VERIFICATION_TOKEN", "")
    FEISHU_ENABLED: bool = environ.get("FEISHU_ENABLED", "false").lower() == "true"
    FEISHU_API_BASE_URL: str = environ.get("FEISHU_API_BASE_URL", "https://open.feishu.cn")
    FEISHU_SDK_LOG_LEVEL: str = environ.get("FEISHU_SDK_LOG_LEVEL", "WARNING")

    # 向量模型配置
    EMBEDDING_API_KEY: str = environ.get("EMBEDDING_API_KEY", environ.get("OPENAI_API_KEY", ""))
    EMBEDDING_BASE_URL: str = environ.get("EMBEDDING_BASE_URL", environ.get("OPENAI_BASE_URL", ""))
    EMBEDDING_MODEL: str = environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    KNOWLEDGE_EMBEDDING_MODEL: str = environ.get("KNOWLEDGE_EMBEDDING_MODEL") or EMBEDDING_MODEL
    USE_LOCAL_EMBEDDINGS: bool = environ.get("USE_LOCAL_EMBEDDINGS", "false").lower() == "true"

    # 重排序模型配置，未完整配置时保留原检索排序。
    RERANK_API_KEY: str = environ.get("RERANK_API_KEY", "")
    RERANK_BASE_URL: str = environ.get("RERANK_BASE_URL", "")
    RERANK_MODEL: str = environ.get("RERANK_MODEL", "")

    DATA_PATH: str = environ.get("DATA_PATH", "backend/app/data/sample")
    LOG_LEVEL: str = environ.get("LOG_LEVEL", "DEBUG")
    DATABASE_HOST: str = environ.get("DATABASE_HOST", "localhost")
    DATABASE_PORT: int = int(environ.get("DATABASE_PORT", "5432"))
    DATABASE_NAME: str = environ.get("DATABASE_NAME", "multi_agent")
    DATABASE_USER: str = environ.get("DATABASE_USER", "postgres")
    DATABASE_PASSWORD: str = environ.get("DATABASE_PASSWORD", "")
    DATABASE_SCHEMA: str = environ.get("DATABASE_SCHEMA", "travel")
    FRONTEND_ORIGINS: str = environ.get("FRONTEND_ORIGINS", "")
    QDRANT_URL: str = environ.get("QDRANT_URL", "http://localhost:6333")
    QDRANT_KEY: str = environ.get("QDRANT_KEY", "")
    QDRANT_KNOWLEDGE_COLLECTION: str = environ.get("QDRANT_KNOWLEDGE_COLLECTION", "knowledge_documents")
    RECREATE_COLLECTIONS: bool = environ.get("RECREATE_COLLECTIONS", "False")
    LIMIT_ROWS: int = environ.get("LIMIT_ROWS", "100")

    # WooCommerce API 配置
    # WOOCOMMERCE_API_URL 应为 WordPress 站点基础 URL（例如 "https://yourstore.com"）
    # 系统会自动追加 "/wp-json/wc/v3" 以生成完整接口地址
    WOOCOMMERCE_CONSUMER_KEY: str = environ.get("WOOCOMMERCE_CONSUMER_KEY", "")
    WOOCOMMERCE_CONSUMER_SECRET: str = environ.get("WOOCOMMERCE_CONSUMER_SECRET", "")
    WOOCOMMERCE_API_URL: str = environ.get("WOOCOMMERCE_API_URL", "")

    # 表单提交 API 配置
    FORM_SUBMISSION_API_URL: str = environ.get("FORM_SUBMISSION_API_URL", "")

    # 博客搜索 API 配置
    BLOG_SEARCH_API_URL: str = environ.get("BLOG_SEARCH_API_URL", "")


def get_settings():
    return Config()
