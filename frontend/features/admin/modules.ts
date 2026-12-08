import {
  BookOpen,
  Bot,
  ClipboardList,
  Package,
  Plug,
  ScrollText,
  Settings,
  Users,
  Wrench,
} from "lucide-react";

export const adminModules = {
  knowledge: {
    title: "知识库管理",
    description: "管理共享知识库、文档解析与索引，按城市检索资料。",
    icon: BookOpen,
  },
  products: {
    title: "产品管理",
    description: "上传产品 Excel，预校验航班、酒店和租车资料，确认后批量入库。",
    icon: Package,
  },
  users: {
    title: "用户管理",
    description: "查找平台用户，查看账号状态、角色和关联订单。",
    icon: Users,
  },
  orders: {
    title: "订单管理",
    description: "查找全平台订单，查看业务明细、变更申请和供应商执行记录。",
    icon: ClipboardList,
  },
  tools: {
    title: "工具管理",
    description: "查看内置与 MCP 工具的参数结构、智能体绑定和审批策略。",
    icon: Wrench,
  },
  mcp: {
    title: "MCP 服务",
    description: "配置服务连接，查看工具发现、同步及连接测试结果。",
    icon: Plug,
  },
  agents: {
    title: "智能体管理",
    description: "查看主助手与业务子助手，配置提示词、模型和工具，共享同城知识资料。",
    icon: Bot,
  },
  settings: {
    title: "系统配置",
    description: "配置模型服务、飞书审批与外部集成。",
    icon: Settings,
  },
  audit: {
    title: "审计日志",
    description: "追踪全平台系统操作，按时间、操作者和模块查找执行结果与变更记录。",
    icon: ScrollText,
  },
};

export type AdminModule = keyof typeof adminModules;

export const adminGroups = [
  { title: "业务管理", modules: ["products", "orders", "users"] },
  { title: "智能能力", modules: ["agents", "knowledge", "tools", "mcp"] },
  { title: "系统管理", modules: ["settings", "audit"] },
] as const satisfies readonly {
  title: string;
  modules: readonly AdminModule[];
}[];

export function isAdminModule(module: string): module is AdminModule {
  return Object.hasOwn(adminModules, module);
}
