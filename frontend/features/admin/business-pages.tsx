"use client";

import { useRef, useState, type FormEvent } from "react";
import { api } from "../../lib/api";
import { AdminTabs, Panel } from "./admin-ui";
import { AdminForm, DataTable, JsonDetail, ListPanel, activeOptions, dateFilters, keywordFilter, save,
  useAdminAction, useAdminData, type AdminItem, type FieldSpec } from "./admin-data";

const knowledgeFields: FieldSpec[] = [
  { name: "name", label: "知识库名称", required: true }, { name: "description", label: "描述", type: "textarea" },
  { name: "status", label: "状态", type: "select", options: activeOptions },
  { name: "agent_ids", label: "绑定智能体 ID", type: "ids", help: "多个 ID 用逗号分隔，可在智能体目录查看。" },
];

function KnowledgeDocuments({ knowledgeId }: { knowledgeId: string }) {
  const state = useAdminData<{ items: AdminItem[] }>(`/admin/knowledge/${knowledgeId}/documents`);
  const action = useAdminAction();
  const formRef = useRef<HTMLFormElement>(null);
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("file") as File;
    await action.run(async () => {
      const result = await api<{ item: AdminItem }>(`/admin/knowledge/${knowledgeId}/documents?filename=${encodeURIComponent(file.name)}`,
        { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
      state.reload();
      if (result.item.parse_status === "failed") throw new Error(String(result.item.error));
      formRef.current?.reset();
    }, "文档上传、解析和索引已完成。");
  }
  return <div className="stack">
    <form className="stack" ref={formRef} onSubmit={upload} aria-label="上传文档">
      <label className="field">本地文档<input type="file" name="file" accept=".md,.txt,.pdf,.docx" required /></label>
      <p className="muted">支持 md、txt、pdf、docx，最大 20 MB。扫描 PDF 需要先进行 OCR。</p>
      <button className="button primary" disabled={action.busy}>{action.busy ? "正在解析…" : "上传并解析"}</button>
    </form>
    {action.feedback}{state.error && <p role="alert" className="notice error">{state.error}</p>}
    {state.loading && <p role="status">正在读取文档…</p>}
    {state.data?.items.map(item => <div key={item.id} className="admin-detail-block stack">
      <strong>{String(item.name)}</strong><span>解析：{String(item.parse_status)} · 全文索引：{String(item.index_status)} · {String(item.chunk_count)} 块</span>
      {!!item.error && <p className="notice error">{String(item.error)}</p>}
      <div className="toolbar">
        <button className="button secondary small" disabled={action.busy} onClick={() => action.run(async () => {
          const result = await api<{ item: AdminItem }>(`/admin/documents/${item.id}/retry`, { method: "POST" });
          state.reload(); if (result.item.parse_status === "failed") throw new Error(String(result.item.error));
        }, "文档重新解析并建立索引。")}>重试解析或索引</button>
        <button className="button danger small" disabled={action.busy} onClick={() => {
          if (window.confirm(`确认删除文档“${item.name}”？`)) void action.run(async () => {
            await api(`/admin/documents/${item.id}`, { method: "DELETE" }); state.reload();
          }, "文档已删除。");
        }}>删除文档</button>
      </div>
    </div>)}
    {state.data?.items.length === 0 && <p className="empty-state">此知识库暂无文档。</p>}
  </div>;
}

function KnowledgeSearch({ knowledgeId }: { knowledgeId: string }) {
  const [result, setResult] = useState<AdminItem[]>([]);
  return <div className="admin-two-column"><Panel title="检索参数">
    <AdminForm label="知识库检索" fields={[{ name: "query", label: "检索问题", type: "textarea", required: true },
      { name: "top_k", label: "返回条数（1–50）", type: "number", required: true }]} item={{ top_k: 5 }} submitLabel="执行检索" onSave={async data => {
      const response = await api<{ items: AdminItem[] }>(`/admin/knowledge/${knowledgeId}/search`, { method: "POST", body: JSON.stringify(data) }); setResult(response.items);
    }} />
  </Panel><Panel title="检索结果"><p className="muted">使用 PostgreSQL 文本分块索引，评分反映关键词匹配程度。</p>
    {result.length ? result.map((item, index) => <JsonDetail key={index} title={String(item.document_name)} value={item} />) : <p className="empty-state">暂无命中文本。</p>}
  </Panel></div>;
}

export function KnowledgePage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [version, setVersion] = useState(0);
  const action = useAdminAction();
  return <div className="admin-page-stack">
    <Panel title="知识库列表"><ListPanel key={version} path="/admin/knowledge" title="知识库列表" filters={[keywordFilter,
      { name: "status", label: "状态", type: "select", options: [["", "全部状态"], ...activeOptions] }]}
      columns={[["name", "名称"], ["id", "ID"], ["description", "描述"], ["document_count", "文档数"], ["status", "状态"], ["updated_at", "更新时间"]]}
      selectedId={selected?.id} onSelect={item => setSelected(item)} />
      <button className="button secondary" onClick={() => setSelected(null)}>新建知识库</button>
    </Panel>
    <AdminTabs label="知识库栏目" items={[
      { title: "知识库", content: <Panel title={selected ? "知识库配置" : "新建知识库"}>
        <AdminForm key={selected?.id ?? "new"} label="知识库配置" fields={knowledgeFields} item={selected ?? { status: "active", agent_ids: [] }} onSave={async data => {
          const result = await save(selected ? `/admin/knowledge/${selected.id}` : "/admin/knowledge", data, selected ? "PUT" : "POST");
          setSelected(result.item); setVersion(value => value + 1);
        }} />
        {selected && <button className="button danger" disabled={action.busy} onClick={() => {
          if (window.confirm("确认删除知识库及其中全部文档和索引？")) void action.run(async () => {
            await api(`/admin/knowledge/${selected.id}`, { method: "DELETE" }); setSelected(null); setVersion(value => value + 1);
          }, "知识库已删除。");
        }}>删除知识库</button>}{action.feedback}
      </Panel> },
      { title: "文档", content: <Panel title="文档解析与索引">{selected ? <KnowledgeDocuments key={selected.id} knowledgeId={String(selected.id)} /> : <p className="empty-state">请先选择知识库。</p>}</Panel> },
      { title: "检索测试", content: selected ? <KnowledgeSearch key={selected.id} knowledgeId={String(selected.id)} /> : <Panel title="检索测试"><p>请先选择知识库。</p></Panel> },
      { title: "智能体绑定", content: <Panel title="知识库绑定">{selected ? <AdminForm key={selected.id} label="知识库绑定" fields={[knowledgeFields[3]]} item={selected} onSave={async data => {
        const result = await save(`/admin/knowledge/${selected.id}`, data); setSelected(result.item); setVersion(value => value + 1);
      }} /> : <p>请先选择知识库。</p>}</Panel> },
    ]} />
  </div>;
}

export function UsersPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [version, setVersion] = useState(0);
  const detail = useAdminData<{ item: AdminItem; orders: AdminItem[] }>(selected ? `/admin/users/${selected.id}` : null);
  return <div className="admin-page-stack"><Panel title="用户列表">
    <ListPanel key={version} path="/admin/users" title="用户列表" selectedId={selected?.id} onSelect={setSelected}
      filters={[keywordFilter, { name: "status", label: "账号状态", type: "select", options: [["", "全部状态"], ...activeOptions] },
        { name: "role", label: "角色", type: "select", options: [["", "全部角色"], ["user", "普通用户"], ["admin", "管理员"]] }]}
      columns={[["username", "账号"], ["id", "用户 ID"], ["passenger_id", "乘客 ID"], ["status", "状态"], ["roles", "角色"], ["created_at", "创建时间"]]} />
  </Panel><div className="admin-two-column"><Panel title="用户详情">
    {detail.error && <p role="alert" className="notice error">{detail.error}</p>}
    {detail.loading && <p>正在加载…</p>}
    {detail.data ? <AdminForm key={String(selected?.id) + version} label="用户状态与角色" item={detail.data.item}
      fields={[{ name: "username", label: "账号", readOnly: true }, { name: "status", label: "账号状态", type: "select", options: activeOptions },
        { name: "roles", label: "角色 ID", type: "ids", help: "可选 user、admin，多个角色用逗号分隔。" }, { name: "reason", label: "变更原因", type: "textarea" }]}
      submitLabel="保存状态与角色" onSave={async data => { await save(`/admin/users/${selected!.id}`, data); detail.reload(); setVersion(value => value + 1); }} /> : !detail.loading && <p>请先选择用户。</p>}
  </Panel><Panel title="关联订单">{detail.data ? <DataTable label="关联订单" items={detail.data.orders}
    columns={[["order_no", "订单号"], ["order_type", "类型"], ["status", "状态"], ["created_at", "创建时间"]]} /> : <p>请先选择用户。</p>}</Panel></div></div>;
}

export function OrdersPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/orders/${selected.id}` : null);
  const action = useAdminAction();
  const item = detail.data?.item;
  return <div className="admin-page-stack"><Panel title="全平台订单">
    <ListPanel path="/admin/orders" title="全平台订单" selectedId={selected?.id} onSelect={setSelected}
      filters={[keywordFilter, { name: "user_id", label: "用户 ID", type: "number" },
        { name: "order_type", label: "订单类型", type: "select", options: [["", "全部类型"], ["flight", "航班"], ["hotel", "酒店"], ["car", "租车"], ["trip", "本地游"]] },
        { name: "status", label: "状态", type: "select", options: [["", "全部状态"], ["pending", "待处理"], ["processing", "处理中"], ["confirmed", "已确认"], ["cancelled", "已取消"], ["failed", "失败"]] }, ...dateFilters]}
      columns={[["order_no", "订单号"], ["username", "用户"], ["order_type", "类型"], ["status", "订单状态"], ["created_at", "创建时间"]]} />
  </Panel><Panel title="订单详情">
    {detail.error && <p role="alert" className="notice error">{detail.error}</p>}{detail.loading && <p>正在加载…</p>}
    {item ? <><div className="admin-details-grid">
      <JsonDetail title="业务明细" value={{ order_no: item.order_no, user: item.user, total_amount_minor: item.total_amount_minor, currency: item.currency, detail: item.detail, segments: item.segments, passengers: item.passengers }} />
      <JsonDetail title="状态历史" value={item.status_history} /><JsonDetail title="变更申请" value={item.change_requests} /><JsonDetail title="供应商执行" value={item.supplier_attempts} />
    </div><p className="muted">管理操作创建原用户的审批申请，通过后执行供应商操作。</p><div className="toolbar">
      <button className="button danger" disabled={action.busy || item.status !== "confirmed"} onClick={() => {
        if (window.confirm("确认发起订单取消审批？")) void action.run(async () => {
          await api(`/admin/orders/${item.id}/cancel-request`, { method: "POST" }); detail.reload();
        }, "取消审批申请已创建。");
      }}>申请取消</button>
      <button className="button secondary" disabled={action.busy || item.status !== "failed"} onClick={() => {
        if (window.confirm("确认为此失败订单发起重试审批？")) void action.run(async () => {
          await api(`/admin/orders/${item.id}/retry-request`, { method: "POST" }); detail.reload();
        }, "重试审批申请已创建。");
      }}>申请重试</button>
    </div>{action.feedback}
      {item.status === "confirmed" && <AdminForm key={item.id} label="订单变更申请" submitLabel="发起变更审批" fields={item.order_type === "flight"
        ? [{ name: "new_flight_id", label: "新航班产品 ID", type: "number", required: true }]
        : [{ name: "start_date", label: item.order_type === "trip" ? "出行日期" : "开始日期", type: "date", required: true },
          ...(item.order_type === "trip" ? [{ name: "participant_count", label: "参与人数", type: "number", required: true } as FieldSpec]
            : [{ name: "end_date", label: "结束日期", type: "date", required: true } as FieldSpec])]}
        onSave={async data => { await api(`/admin/orders/${item.id}/update-request`, { method: "POST", body: JSON.stringify(data) }); detail.reload(); }} />}
    </> : !detail.loading && <p>请先选择订单。</p>}
  </Panel></div>;
}

export function AuditPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/audit/${selected.id}` : null);
  return <div className="admin-page-stack"><Panel title="事件列表"><ListPanel path="/admin/audit" title="审计事件" onSelect={setSelected} selectedId={selected?.id}
    filters={[...dateFilters, { name: "actor_id", label: "操作者 ID", type: "number" },
      { name: "category", label: "事件类别", type: "select", options: [["", "全部类别"], ["configuration", "配置变更"], ["order", "订单操作"], ["approval", "审批"], ["tool_error", "工具错误"]] },
      { name: "target_type", label: "对象类型" }, { name: "result", label: "执行结果", type: "select", options: [["", "全部结果"], ["success", "成功"], ["failed", "失败"]] }]}
    columns={[["created_at", "时间"], ["actor_name", "操作者"], ["category", "类别"], ["action", "动作"], ["target_type", "对象类型"], ["target_id", "对象 ID"], ["result", "执行结果"], ["summary", "摘要"]]} />
  </Panel><Panel title="事件详情">{detail.error && <p className="notice error" role="alert">{detail.error}</p>}
    {detail.data ? <div className="admin-details-grid"><JsonDetail title="业务事件" value={{ ...detail.data.item, before_data: undefined, after_data: undefined, details: undefined }} />
      <JsonDetail title="变更前" value={detail.data.item.before_data} /><JsonDetail title="变更后" value={detail.data.item.after_data} /><JsonDetail title="上下文" value={detail.data.item.details} /></div>
      : <p>{detail.loading ? "正在加载…" : "请先选择审计事件。"}</p>}</Panel></div>;
}
