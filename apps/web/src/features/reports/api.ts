import { page, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { usePages } from "../../shared/api/usePages";
import type { Report } from "./types";

const REPORTS_PAGE = 10;

export const reportsApi = {
  /** A project's reports, the newest first, with how many it has in all. */
  list: (project: number, offset = 0, signal?: AbortSignal) =>
    page<Report>(`/api/projects/${project}/reports${qs({ limit: REPORTS_PAGE, offset: offset || undefined })}`, {
      signal,
    }),
};

/** A project's reports, loaded 10 at a time. */
export const useReports = (project: number) =>
  usePages(keys.reports(project), (offset, signal) => reportsApi.list(project, offset, signal));
