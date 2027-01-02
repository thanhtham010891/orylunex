/** The address of a page of a project's wiki; without one, of the wiki; `new`, of the form of a page. */
export const wikiHref = (project: number, page?: number | "new") =>
  `/projects/${project}/wiki${page === undefined ? "" : `/${page}`}`;
