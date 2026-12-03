"use client";

import { useState } from "react";
import { api } from "../../lib/api";
import { AdminDrawer, AdminTabs, Panel } from "./admin-ui";
import { AdminForm, DataTable, JsonDetail, ListPanel, enabledFilter, keywordFilter, save,
  useAdminAction, useAdminData, type AdminItem, type FieldSpec } from "./admin-data";

const bindingHelp = "多个 ID 用逗号分隔，ID 可在对应管理列表查看。";

function ToolEditor({ item, onSaved }: { item: AdminItem; onSaved: () => void }) {
  const logs = useAdminData<{ items: AdminItem[] }>(`/admin/tools/${item.id}/logs`);
  const [result, setResult] = useState<unknown>(null);
  return <div className="admin-page-stack"><div className="admin-two-column">
    <Panel title="工具配置"><AdminForm label="工具配置" item={item} fields={[
      { name: "description", label: "工具说明", type: "textarea" },
      { name: "input_schema", label: "参数 JSON Schema", type: "json", required: true, readOnly: item.source === "builtin", help: item.source === "builtin" ? "内置工具参数由函数定义，只读。" : undefined },
      { name: "agent_ids", label: "绑定智能体 ID", type: "ids", help: bindingHelp },
      { name: "approval_policy", label: "审批策略", type: "select", options: [["always", "始终审批"], ["sensitive", "敏感操作审批"], ["never", "无需审批"]] },
      { name: "enabled", label: "启用工具", type: "checkbox" },
    ]} onSave={async data => { await save(`/admin/tools/${item.id}`, data); onSaved(); }} /></Panel>
    <Panel title="调用测试"><AdminForm label="工具调用测试" fields={[{ name: "arguments", label: "测试参数 JSON", type: "json", required: true }]}
      item={{ arguments: {} }} submitLabel="执行测试" onSave={async data => {
        const result = await api<{ executed: boolean; success?: boolean; error_message?: string }>(`/admin/tools/${item.id}/test`, { method: "POST", body: JSON.stringify(data) }); setResult(result); logs.reload();
        if (result.executed && !result.success) throw new Error(result.error_message ?? "工具测试失败。");
      }} /><JsonDetail title="执行结果" value={result} /></Panel>
  </div><Panel title="调用日志">{logs.error && <p role="alert" className="notice error">{logs.error}</p>}
    {logs.data && <DataTable label="工具调用日志" items={logs.data.items} columns={[["created_time", "调用时间"], ["action", "动作"], ["result", "状态"], ["details", "调用信息"]]} />}
  </Panel></div>;
}

export function ToolsPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [version, setVersion] = useState(0);
  return <div className="admin-page-stack"><AdminTabs label="工具来源" items={(["builtin", "mcp"] as const).map(source => ({
    title: source === "builtin" ? "内置工具" : "MCP 工具", content: <Panel title={source === "builtin" ? "内置工具列表" : "MCP 工具列表"}>
      <ListPanel key={version} title="工具列表" path={"/admin/tools?source=" + source} filters={[keywordFilter, enabledFilter]}
        selectedId={selected?.id} onSelect={setSelected} columns={[["name", "工具名称"], ["id", "工具 ID"], ["description", "用途"], ["enabled", "启用状态"], ["approval_policy", "审批策略"]]} />
    </Panel>,
  }))} /><AdminDrawer open={selected !== null} title={`工具详情 · ${selected?.name ?? ""}`} onClose={() => setSelected(null)}>{selected && <ToolEditor key={String(selected.id) + version} item={selected} onSaved={() => {
    void api<{ item: AdminItem }>(`/admin/tools/${selected.id}`).then(data => { setSelected(data.item); setVersion(value => value + 1); });
  }} />}</AdminDrawer></div>;
}

const mcpFields: FieldSpec[] = [
  { name: "name", label: "连接名称", required: true },
  { name: "transport", label: "传输协议", type: "select", options: [["streamable_http", "Streamable HTTP"], ["sse", "HTTP + SSE"]] },
  { name: "url", label: "服务 URL", type: "url", required: true },
  { name: "auth_type", label: "鉴权方式", type: "select", options: [["none", "无需鉴权"], ["bearer", "Bearer 令牌"], ["header", "请求头"]] },
  { name: "header_name", label: "请求头名称（请求头鉴权时使用）" },
  { name: "credential", label: "新凭据", type: "password", help: "编辑时留空保留已存凭据。" },
  { name: "enabled", label: "启用服务", type: "checkbox" },
];

export function McpPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [editing, setEditing] = useState(false);
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<unknown>(null);
  const action = useAdminAction();
  return <div className="admin-page-stack"><Panel title="MCP 服务列表" actions={<button className="button primary" onClick={() => { setSelected(null); setResult(null); setEditing(true); }}>新增连接</button>}><ListPanel key={version} path="/admin/mcp" title="MCP 服务列表" filters={[keywordFilter, enabledFilter]}
    selectedId={selected?.id} onSelect={item => { setSelected(item); setResult(null); setEditing(true); }}
    columns={[["name", "名称"], ["transport", "协议"], ["url", "服务 URL"], ["enabled", "启用状态"], ["runtime_status", "连接状态"], ["last_checked", "最近检查"]]} />
  </Panel><AdminDrawer open={editing} title={selected ? "MCP 连接详情" : "新增 MCP 连接"} onClose={() => { if (!action.busy) { setEditing(false); setSelected(null); } }}><div className="admin-page-stack"><Panel title="连接配置">
    <p className="muted">{selected?.credential_configured ? "已保存凭据，留空保留。" : "尚未保存凭据。"}</p>
    <AdminForm key={selected?.id ?? "new"} label="MCP 连接配置" item={selected ?? { transport: "streamable_http", auth_type: "none", header_name: "Authorization", enabled: true }} fields={mcpFields}
      onSave={async data => { const response = await save(selected ? `/admin/mcp/${selected.id}` : "/admin/mcp", data, selected ? "PUT" : "POST"); setSelected(response.item); setVersion(value => value + 1); }} />
  </Panel><Panel title="连接测试与工具发现"><div className="toolbar">{([['test', '测试连接'], ['discover', '发现工具'], ['sync', '同步工具']] as const).map(([operation, label]) =>
    <button className="button secondary" key={operation} disabled={!selected || action.busy} onClick={() => action.run(async () => {
      const response = await api<{ success: boolean; error_message?: string }>(`/admin/mcp/${selected!.id}/${operation}`, { method: "POST" });
      setResult(response); setVersion(value => value + 1);
      if (!response.success) throw new Error(response.error_message);
    }, label + "完成。")}>{label}</button>)}
    {selected && <button className="button danger" disabled={action.busy} onClick={() => {
      if (window.confirm("确认删除此连接及同步的工具绑定？")) void action.run(async () => {
        await api(`/admin/mcp/${selected.id}`, { method: "DELETE" }); setSelected(null); setEditing(false); setVersion(value => value + 1);
      }, "MCP 连接已删除。");
    }}>删除连接</button>}</div>{action.feedback}<JsonDetail title="执行结果" value={result} />
  </Panel></div></AdminDrawer>{!editing && action.feedback}</div>;
}

export function AgentsPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [version, setVersion] = useState(0);
  const models = useAdminData<{ items: AdminItem[] }>("/admin/settings?kind=model&page_size=100");
  return <div className="admin-page-stack"><AdminTabs label="智能体类别" items={([['primary', '主助手'], ['business', '业务子助手']] as const).map(([category, title]) => ({
    title, content: <Panel title={title + "列表"}><ListPanel key={version} path={"/admin/agents?category=" + category} title={title + "列表"} filters={[keywordFilter, enabledFilter]}
      onSelect={setSelected} selectedId={selected?.id} columns={[["name", "名称"], ["id", "智能体 ID"], ["model_id", "模型"], ["enabled", "启用状态"], ["knowledge_base_ids", "知识库绑定"], ["tool_ids", "工具绑定"]]} /></Panel>,
  }))} /><AdminDrawer open={selected !== null} title={`智能体配置 · ${selected?.name ?? ""}`} onClose={() => setSelected(null)}>{selected && <AdminForm key={String(selected.id) + version} label="智能体配置" item={selected} fields={[
    { name: "name", label: "智能体名称", required: true },
    { name: "model_id", label: "模型服务", type: "select", options: models.data?.items.map(item => [String(item.id), String(item.name)]), required: true },
    { name: "prompt", label: "提示词", type: "textarea", required: true, help: "变量支持 {user_info}、{time} 和 {messages}。" },
    { name: "knowledge_base_ids", label: "绑定知识库 ID", type: "ids", help: bindingHelp },
    { name: "tool_ids", label: "绑定工具 ID", type: "ids", help: bindingHelp }, { name: "enabled", label: "启用智能体", type: "checkbox" },
  ]} onSave={async data => { const result = await save(`/admin/agents/${selected.id}`, data); setSelected(result.item); setVersion(value => value + 1); }} />}
  </AdminDrawer></div>;
}

const settingFields: Record<string, FieldSpec[]> = {
  model: [{ name: "name", label: "服务名称", required: true }, { name: "base_url", label: "服务 URL", type: "url", required: true },
    { name: "model", label: "模型名称（model）", required: true }, { name: "api_key", label: "新 API 密钥", type: "password", help: "留空保留原密钥。" }, { name: "enabled", label: "启用模型服务", type: "checkbox" }],
  feishu: [{ name: "name", label: "配置名称", required: true }, { name: "app_id", label: "应用 ID", required: true },
    { name: "approval_code", label: "审批定义编码", required: true }, { name: "applicant_user_id", label: "申请人用户 ID" }, { name: "form_field_id", label: "表单字段 ID" },
    { name: "app_secret", label: "新应用密钥", type: "password", help: "留空保留原密钥。" }, { name: "enabled", label: "启用飞书审批", type: "checkbox" }],
  integration: [{ name: "name", label: "集成名称", required: true }, { name: "url", label: "服务 URL", type: "url" },
    { name: "config", label: "集成设置 JSON", type: "json", required: true }, { name: "secret", label: "新集成凭据", type: "password", help: "留空保留原凭据。" }, { name: "enabled", label: "启用集成", type: "checkbox" }],
};

function SettingEditor({ kind, title }: { kind: string; title: string }) {
  const state = useAdminData<{ items: AdminItem[] }>("/admin/settings?kind=" + kind + "&page_size=100");
  const [selectedId, setSelectedId] = useState<string | number | null>(null);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(false);
  const [result, setResult] = useState<unknown>(null);
  const action = useAdminAction();
  const selected = creating ? null : state.data?.items.find(item => item.id === selectedId);
  return <Panel title={title}>
    {state.error && <p role="alert" className="notice error">{state.error}</p>}{state.loading && <p>正在加载配置…</p>}
    {state.data && <><DataTable label={title} items={state.data.items} columns={[["name", "名称"], ["id", "配置 ID"], ["enabled", "启用状态"]]} selectedId={selected?.id} onSelect={item => { setSelectedId(item.id); setCreating(false); setEditing(true); }} />
      {(kind !== "feishu" || !state.data.items.length) && <button className="button primary admin-create-button" onClick={() => { setCreating(true); setResult(null); setEditing(true); }}>{kind === "feishu" ? "配置飞书审批" : "新增配置"}</button>}
      <AdminDrawer open={editing} title={creating ? `新增${title}` : title} onClose={() => { if (!action.busy) { setEditing(false); setSelectedId(null); setCreating(false); } }}>
      <p className="muted">{selected && (selected.api_key_configured || selected.app_secret_configured || selected.secret_configured) ? "凭据已配置，留空保留。" : "凭据尚未配置。"}</p>
      <AdminForm key={String(selected?.id ?? "new") + String(state.data.items.find(item => item.id === selected?.id)?.updated_time ?? "")} label={title} item={selected ?? { name: "", config: {}, enabled: false }} fields={settingFields[kind]}
        onSave={async data => {
          const result = await save(selected ? `/admin/settings/${selected.id}` : "/admin/settings", { ...data, kind }, selected ? "PUT" : "POST");
          setSelectedId(result.item.id); setCreating(false); state.reload();
        }} />
      {selected && kind !== "integration" && <button className="button secondary" disabled={action.busy} onClick={() => action.run(async () => {
        const result = await api<{ success: boolean; error_message?: string }>(`/admin/settings/${selected.id}/test`, { method: "POST" }); setResult(result);
        if (!result.success) throw new Error(result.error_message);
      }, "连接测试通过。")}>测试连接</button>}{action.feedback}{result !== null && <JsonDetail title="连接测试结果" value={result} />}
      </AdminDrawer>
    </>}
  </Panel>;
}

export function SettingsPage() {
  return <AdminTabs label="配置类别" items={([['model', '模型服务'], ['feishu', '飞书审批'], ['integration', '集成配置']] as const).map(([kind, title]) => ({
    title, content: <SettingEditor kind={kind} title={title} />,
  }))} />;
}
