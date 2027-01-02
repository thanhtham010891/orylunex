import { formatDateTime } from "../../shared/lib/format";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Section } from "../../shared/ui/Section";
import { Markdown } from "../../shared/ui/Markdown";
import { ShowMore } from "../../shared/ui/ShowMore";
import { useReports } from "./api";

/** On a project's page, the reports its PM agent posted, the newest first. Nothing while there is none. */
export function ReportsPanel({ project }: { project: number }) {
  const reports = useReports(project);
  if (reports.isLoading) return <SkeletonList count={1} />;
  if (reports.error) return <QueryError error={reports.error} what="Reports" />;
  if (!reports.items.length) return null;
  return (
    <Section id="project-reports" icon="file" title="Reports" count={reports.total}>
      <ol className="grid gap-5">
        {reports.items.map((r) => (
          <li key={r.id} aria-labelledby={`report-${r.id}`}>
            <h3 id={`report-${r.id}`} className="font-medium text-fg">
              {r.title}
            </h3>
            <p className="mb-2 text-xs text-muted">
              {r.author ? r.author.name : "A deleted agent"}, {formatDateTime(r.created_at)}
            </p>
            <Markdown text={r.body} />
          </li>
        ))}
      </ol>
      <ShowMore list={reports} shown={reports.items.length} what="reports" className="mt-4" />
    </Section>
  );
}
