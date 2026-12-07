"use client";

import type { ReactNode } from "react";
import { Breadcrumb } from "antd";
import { ChevronRight, House } from "lucide-react";

export function LocationBreadcrumb({ label, root, current, compactOnMobile = false }: {
  label: string;
  root: ReactNode;
  current: ReactNode;
  compactOnMobile?: boolean;
}) {
  return <nav className={`app-location${compactOnMobile ? " app-location-compact" : ""}`} aria-label={label}>
    <span className="app-location-icon" aria-hidden="true"><House size={17} /></span>
    <Breadcrumb separator={<ChevronRight size={13} aria-hidden="true" />} items={[
      { title: root },
      { title: <span className="app-location-current" aria-current="page">{current}</span> },
    ]} />
  </nav>;
}
