import { dateTime, money } from "../../lib/format";
import { displayDistance, displayDuration, routeModes } from "../route-planning/route-data";
import type { SavedTravelPlan } from "./travel-data";

function text(value: string): string {
  return value.replace(/\s+/g, " ").trim().replace(/([\\`*_{}\[\]<>#|])/g, "\\$1");
}

export function travelPlanFilename(title: string): string {
  const name = title.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "-").trim().replace(/^\.+|[ .]+$/g, "").slice(0, 100) || "旅行方案";
  return `${/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name) ? `行程-${name}` : name}.md`;
}

export function travelPlanMarkdown(saved: SavedTravelPlan): string {
  const { plan } = saved;
  const lines = [
    `# ${text(plan.title)}`, "",
    `保存时间：${dateTime(saved.created_time)}（北京时间）`, "",
    "## 方案总览", "",
    `- 路线：${text(plan.request.origin)} → ${text(plan.request.destination)}`,
    `- 游玩天数：${plan.request.days} 天`,
    `- 出行人数：${plan.request.traveler_count} 人`,
    `- 总预算：${money(plan.request.budget)}`,
    `- 预计全员总费用：${money(plan.budget.total)}`,
    `- 预计人均费用：${money(plan.budget.per_person)}`, "",
    text(plan.summary), "", "## 往返交通建议", "", text(plan.transport), "",
  ];
  for (const option of plan.transport_options ?? []) {
    lines.push(`### ${option.mode === "flight" ? "航班建议" : "高铁建议"}${option.recommended ? "（优先推荐）" : ""}`, "", text(option.advice), "");
  }
  if (plan.transport_options?.length) lines.push("未指定出发日期，以上为交通方式建议；具体班次、直达或中转可行性、余票和票价请按日期查询。", "");
  lines.push("## 每日行程", "");
  for (const day of plan.days) {
    lines.push(`### 第 ${day.day} 天 · ${text(day.title)}`, "");
    day.stops.forEach((stop, index) => {
      lines.push(`#### ${index + 1}. ${text(stop.place.name)}`, "", `- 建议游玩：${stop.visit_minutes} 分钟`);
      if (stop.place.address) lines.push(`- 地址：${text(stop.place.address)}`);
      lines.push("", text(stop.note), "");
      const leg = day.legs[index];
      if (!leg) return;
      lines.push(`**${text(leg.origin.name)} → ${text(leg.destination.name)}**`, "");
      if (leg.route) {
        const mode = routeModes.find(item => item.value === leg.mode)?.label ?? leg.mode;
        lines.push(`- 交通方式：${mode} · ${displayDistance(leg.route.distance)} · ${displayDuration(leg.route.duration)}`);
        if (leg.route.cost !== null) lines.push(`- 预计路线费用：${money(leg.route.cost)}`);
        lines.push("");
        leg.route.steps.forEach((step, stepIndex) => lines.push(`${stepIndex + 1}. ${text(step.instruction)}`));
        lines.push("");
      } else lines.push(`交通提示：${text(leg.message)}`, "");
    });
    lines.push("#### 餐饮建议", "", text(day.dining), "", "#### 住宿建议", "", text(day.lodging), "");
  }
  lines.push("## 预算拆分", "", "全员整趟费用估算，金额单位为人民币。", "", "| 项目 | 预计费用 |", "| --- | ---: |");
  const budgetLabels = { intercity: "往返交通", local_transport: "当地交通", lodging: "住宿", dining: "餐饮", tickets: "景点门票", reserve: "机动费用" } as const;
  for (const key of Object.keys(budgetLabels) as (keyof typeof budgetLabels)[]) {
    lines.push(`| ${budgetLabels[key]} | ${money(plan.budget[key])} |`);
  }
  lines.push(`| 预计合计 | ${money(plan.budget.total)} |`, "");
  if (plan.budget.over_budget > 0) lines.push(`预计超出预算 ${money(plan.budget.over_budget)}。`, "");
  if (plan.tips.length) lines.push("## 出行提示", "", ...plan.tips.map(tip => `- ${text(tip)}`), "");
  if (plan.sources.length) lines.push("## 参考资料", "", ...plan.sources.map(source => `- ${text(source)}`), "- 景点与路线：高德地图", "");
  return lines.join("\n");
}
