export type Theme = "light" | "dark";

export function restoreTheme() {
  let theme: Theme = "light";
  try {
    if (localStorage.getItem("travelflow-theme") === "dark") theme = "dark";
  } catch {
    // 存储受限时沿用浅色，不影响页面加载。
  }
  document.documentElement.dataset.theme = theme;
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("travelflow-theme", theme);
  } catch {
    // 存储受限时仍保留本次页面的主题切换。
  }
}
