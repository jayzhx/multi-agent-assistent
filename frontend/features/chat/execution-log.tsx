"use client";
import { Activity, ChevronDown } from "lucide-react";
import { useWorkspace } from "./workspace-provider";
import { dateTime } from "../../lib/format";
export function ExecutionLog() {
  const { logs } = useWorkspace();
  return (
    <details className="execution-log">
      <summary>
        <Activity size={16} aria-hidden="true" />
        <span>查看执行记录</span>
        <span className="muted">最近 {logs.length} 条</span>
        <ChevronDown size={16} aria-hidden="true" />
      </summary>
      <div className="log-entries">
        {logs.length ? (
          [...logs].reverse().map((log, index) => (
            <article className="log-entry" key={`${log.timestamp}-${index}`}>
              <div>
                <strong>
                  {log.type === "error"
                    ? "处理异常"
                    : log.type === "tool_call"
                      ? "查询或处理服务"
                      : log.type === "tool_result"
                        ? "收到服务结果"
                        : log.type === "user_input"
                          ? "用户确认"
                          : "流程更新"}
                </strong>
                <time>{dateTime(log.timestamp)}</time>
              </div>
              <details>
                <summary>处理说明</summary>
                <p className="muted">{log.type === 'error' ? '本次处理出现异常。请在助手回复或订单详情中核对结果；需要帮助时可提供此记录的时间。' : log.type === 'tool_call' ? '助手已向相关出行服务发起查询或处理请求。' : log.type === 'tool_result' ? '相关服务已返回结果，是否完成请以订单状态和业务回复为准。' : '当前会话已记录此项处理。'}</p>
              </details>
            </article>
          ))
        ) : (
          <p className="muted">当前会话还没有执行记录。</p>
        )}
      </div>
    </details>
  );
}
