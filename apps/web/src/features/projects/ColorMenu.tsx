import { MoreMenu } from "../../shared/ui/MoreMenu";
import { colorName } from "./projectFormValues";
import { PROJECT_COLORS, type ProjectColor } from "./types";

/** A dot of the color of something: pressed, it shows the colors to choose from. */
export function ColorMenu({
  of,
  color,
  onChange,
}: {
  /** What has the color, for its name. */
  of: string;
  color: ProjectColor;
  onChange: (color: ProjectColor) => void;
}) {
  return (
    <MoreMenu
      rightwards
      label={`Color of ${of}: ${colorName(color)}`}
      triggerClassName="btn btn-icon size-8"
      trigger={<span aria-hidden className="size-4 rounded-full" style={{ background: PROJECT_COLORS[color] }} />}
    >
      <div className="grid w-max grid-cols-5 gap-1 p-1">
        {/* Object.entries of a Record keyed by a union gives exactly that union. */}
        {(Object.entries(PROJECT_COLORS) as [ProjectColor, string][]).map(([key, hex]) => (
          <button
            key={key}
            type="button"
            className="grid size-9 cursor-pointer place-items-center rounded-lg hover:bg-surface-2"
            aria-label={colorName(key)}
            title={colorName(key)}
            aria-pressed={key === color}
            onClick={(e) => {
              onChange(key);
              const menu = e.currentTarget.closest("details");
              menu?.querySelector("summary")?.focus();
              menu?.removeAttribute("open");
            }}
          >
            <span
              aria-hidden
              className={`size-5 rounded-full ${key === color ? "ring-2 ring-fg ring-offset-2 ring-offset-surface" : ""}`}
              style={{ background: hex }}
            />
          </button>
        ))}
      </div>
    </MoreMenu>
  );
}
