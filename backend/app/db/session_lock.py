"""跨进程串行化同一会话的聊天与审批。"""

import asyncio
import time
from contextlib import asynccontextmanager

from backend.app.db.database import get_connection


class SessionBusyError(RuntimeError):
    pass


@asynccontextmanager
async def session_lock(thread_id, *, wait_seconds=0):
    if not thread_id:
        yield
        return
    connection = await asyncio.to_thread(get_connection)
    try:
        connection.autocommit = True
        def acquire():
            return connection.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                                      ("graph-session:" + thread_id,)).fetchone()[0]
        deadline = time.monotonic() + wait_seconds
        while not await asyncio.to_thread(acquire):
            if time.monotonic() >= deadline:
                raise SessionBusyError("当前会话正在处理其他请求，请稍后重试。")
            await asyncio.sleep(0.25)
        yield
    finally:
        # 会话连接关闭时 PostgreSQL 自动释放锁，异常和进程退出也不会遗留锁。
        await asyncio.to_thread(connection.close)
