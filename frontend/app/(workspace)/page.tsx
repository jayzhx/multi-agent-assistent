import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, CarFront, CheckCheck, Hotel, MessageSquare, Plane, Ticket } from "lucide-react";
import { PageHeader } from "../../components/ui";
import "./home.css";

export const metadata: Metadata = { title: "首页 · 行序" };

const services = [
  { title: "航班查询", description: "查询航线，了解改签政策", icon: Plane },
  { title: "酒店查询", description: "挑选酒店，安排目的地住宿", icon: Hotel },
  { title: "租车查询", description: "选择车型，规划取还车安排", icon: CarFront },
];

const shortcuts = [
  { href: "/actions", title: "审批操作", description: "核对当前会话的预订、取消与变更申请，确认后再执行。", icon: CheckCheck, tone: "teal" },
  { href: "/orders", title: "我的订单", description: "查看航班、酒店与租车订单，跟进出行安排和订单状态。", icon: Ticket, tone: "cyan" },
];

export default function HomePage() {
  return (
    <div className="content-page workspace-home">
      <PageHeader title="首页" description="查询出行信息，确认审批操作，随时查看你的订单。" />
      <section className="home-travel" aria-labelledby="home-travel-title">
        <div className="home-travel-copy">
          <span className="home-icon"><MessageSquare size={24} aria-hidden="true" /></span>
          <h2 id="home-travel-title">你的下一站，从这里开始</h2>
          <p>告诉出行助手你的目的地和日期，一起安排航班、酒店与租车。</p>
          <Link className="button primary" href="/travel">进入出行服务<ArrowRight size={17} aria-hidden="true" /></Link>
        </div>
        <div className="home-services" aria-label="出行服务内容">
          {services.map(({ title, description, icon: Icon }) => (
            <div className="home-service" key={title}>
              <Icon size={21} aria-hidden="true" />
              <div><h3>{title}</h3><p>{description}</p></div>
            </div>
          ))}
        </div>
      </section>
      <section className="home-shortcuts" aria-label="常用入口">
        {shortcuts.map(({ href, title, description, icon: Icon, tone }) => (
          <Link className={`home-shortcut home-shortcut-${tone}`} href={href} key={href}>
            <div className="home-shortcut-heading">
              <span className="home-icon"><Icon size={22} aria-hidden="true" /></span>
              <h2>{title}</h2>
              <ArrowUpRight size={19} aria-hidden="true" />
            </div>
            <p>{description}</p>
          </Link>
        ))}
      </section>
    </div>
  );
}
