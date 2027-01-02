import { useOrbit } from "../features/orbit";

/** In the sidebar, beside Orbit: a dot when it works, waits for somebody or stopped with an error; off, nothing. */
export function OrbitMark({ project }: { project: number }) {
  const { data: orbit } = useOrbit(project, { watched: "slowly" });
  if (!orbit?.installed) return null;
  const [look, text] =
    orbit.away && orbit.wanted
      ? ["bg-danger", "does not answer"]
      : orbit.asks > 0
        ? ["bg-primary", "waits for an answer"]
        : orbit.doing !== "off"
          ? ["bg-success", "works"]
          : orbit.reason
            ? ["bg-danger", "stopped"]
            : ["", ""];
  if (!text) return null;
  return (
    <span
      title={`Orbit ${text}`}
      className="flex group-data-folded/side:absolute group-data-folded/side:top-1.5 group-data-folded/side:right-1.5"
    >
      <span aria-hidden="true" className={`size-2 rounded-full ${look}`} />
      <span className="sr-only">, {text}</span>
    </span>
  );
}
