import { setTheme, useTheme } from "../shared/lib/theme";
import { Icon } from "../shared/ui/Icon";

/** Switches this browser between the light and the dark theme. */
export function ThemeToggle() {
  const other = useTheme() === "dark" ? "light" : "dark";
  const label = `Switch to ${other} theme`;
  return (
    <button
      type="button"
      className="btn btn-ghost btn-icon"
      aria-label={label}
      title={label}
      onClick={() => setTheme(other)}
    >
      <Icon name={other === "dark" ? "moon" : "sun"} className="size-4" />
    </button>
  );
}
