import { docsSchema } from "@astrojs/starlight/schema";
import { defineCollection } from "astro:content";
import { glob } from "astro/loaders";
import { ExtendDocsSchema } from "lucode-starlight/schema";
import { join } from "node:path";

const { folder } = JSON.parse(process.env.ORYLUNEX_DOCS!);

export const collections = {
  docs: defineCollection({
    loader: glob({ base: join(folder, "pages"), pattern: "**/*.md" }),
    schema: docsSchema({ extend: ExtendDocsSchema }),
  }),
};
