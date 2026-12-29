import starlight from "@astrojs/starlight";
import { defineConfig } from "astro/config";
import lucode from "lucode-starlight";
import { join } from "node:path";

// One version of the documentation. `build.mjs` runs this once for each, and says here which.
if (!process.env.ORYLUNEX_DOCS) throw new Error("Run `pnpm run build`: it builds every version");
const docs = JSON.parse(process.env.ORYLUNEX_DOCS);

export default defineConfig({
  site: docs.site,
  base: docs.base,
  outDir: docs.out,
  publicDir: join(docs.folder, "public"),
  cacheDir: join(docs.folder, "cache"),
  trailingSlash: "always",
  vite: { define: { __DOCS__: JSON.stringify(docs) } },
  integrations: [
    starlight({
      title: "Orylunex",
      favicon: "/brand/icon.svg",
      sidebar: docs.sidebar,
      // Starlight reads notes (:::caution) only in its own folder and in those named here.
      markdown: { processedDirs: [join(docs.folder, "pages")] },
      social: [{ icon: "github", label: "GitHub", href: "https://github.com/thanhtham010891/orylunex" }],
      customCss: [
        "@fontsource-variable/inter/opsz.css",
        "@fontsource-variable/jetbrains-mono",
        "./src/styles/docs.css",
        "./src/styles/search.css",
      ],
      components: {
        Header: "./src/components/Header.astro",
        PageSidebar: "./src/components/PageSidebar.astro",
      },
      plugins: [
        lucode({
          // Each of the two above says why it is ours.
          warnOverrides: false,
          // Without the base of this version: the theme adds it.
          navLinks: [
            { label: "Docs", link: "/" },
            { label: "Changelog", link: "/changelog/" },
          ],
        }),
      ],
      head: [
        // The theme's switch between light and dark calls this, which Starlight had until some version before 0.43.
        { tag: "script", content: "window.StarlightThemeProvider ??= { updatePickers() {} };" },
        // Search engines lead to the latest version only.
        ...(docs.old ? [{ tag: "meta", attrs: { name: "robots", content: "noindex" } }] : []),
      ],
    }),
  ],
});
