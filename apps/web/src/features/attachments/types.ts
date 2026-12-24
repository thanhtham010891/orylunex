import type { components } from "../../shared/api/schema";

/** The attachment types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type Attachment = Schemas["AttachmentOut"];

/** File types accepted by the API (checked again on the server from the file content). */
export const ATTACHMENT_EXTENSIONS = ["png", "jpg", "jpeg", "gif", "webp", "pdf", "txt", "md", "csv", "json"] as const;
