"use client";

import { useState } from "react";
import { CheckField, DraftForm, SelectField, TextField } from "./admin-ui";
import { useAdminDraftMemory } from "./admin-shell";

export function McpConnectionForm() {
  const memory = useAdminDraftMemory();
  // 先恢复鉴权方式，让条件字段在草稿回填前完成挂载。
  const [authMethod, setAuthMethod] = useState(() => {
    const saved = memory.get("MCP 连接草稿")?.auth_type;
    return saved === "bearer" || saved === "header" ? saved : "none";
  });
  return (
    <DraftForm label="MCP 连接草稿">
      <div className="field-row admin-field-row">
        <TextField label="连接名称" name="name" required />
        <SelectField label="传输协议" name="transport" defaultValue="" required>
          <option value="">请选择</option>
          <option value="streamable_http">Streamable HTTP</option>
          <option value="sse">HTTP + SSE</option>
        </SelectField>
      </div>
      <TextField
        label="服务 URL"
        name="url"
        type="url"
        data-validate="http-url"
        required
      />
      <SelectField
        label="鉴权方式"
        name="auth_type"
        value={authMethod}
        onChange={(event) => setAuthMethod(event.target.value)}
      >
        <option value="none">无需鉴权</option>
        <option value="bearer">Bearer 令牌</option>
        <option value="header">请求头</option>
      </SelectField>
      {authMethod !== "none" && (
        <div className="admin-form-fields" key={authMethod}>
          {authMethod === "header" && (
            <TextField
              label="请求头名称"
              name="header_name"
              required
              pattern="[A-Za-z0-9\-]+"
            />
          )}
          <TextField
            label={authMethod === "bearer" ? "Bearer 令牌" : "请求头凭据"}
            name="credential"
            type="password"
            autoComplete="new-password"
            required
          />
        </div>
      )}
      <CheckField label="启用服务" name="enabled" />
    </DraftForm>
  );
}
