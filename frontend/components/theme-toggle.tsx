"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { applyTheme, type Theme } from "../lib/theme";

export function ThemeToggle({ className = "" }: { className?: string }) {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);

  function toggle() {
    const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(nextTheme);
    setTheme(nextTheme);
  }

  const label = theme === "dark" ? "切换到浅色主题" : "切换到深色主题";
  const Icon = theme === "dark" ? Moon : Sun;
  return (
    <button
      type="button"
      className={`button icon-button theme-toggle ${className}`}
      aria-label={label}
      title={label}
      aria-pressed={theme === "dark"}
      onClick={toggle}
    >
      <Icon size={18} aria-hidden="true" />
    </button>
  );
}
