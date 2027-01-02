import type { components } from "../../shared/api/schema";

/** The attachment types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type Attachment = Schemas["AttachmentOut"];
export type FileLimits = Schemas["AttachmentLimitsOut"];

/** File types accepted by the API (checked again on the server from the file content). */
const OTHER_EXTENSIONS = ["png", "jpg", "jpeg", "gif", "webp", "pdf", "txt", "md", "csv", "json"];
/** Sound may be larger than the other files (`useFileLimits`). */
export const AUDIO_EXTENSIONS = ["webm", "ogg", "m4a", "mp3", "wav"];
export const ATTACHMENT_EXTENSIONS = [...OTHER_EXTENSIONS, ...AUDIO_EXTENSIONS];
