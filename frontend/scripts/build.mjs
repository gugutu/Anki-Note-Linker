import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

import { build } from "esbuild";

const projectRoot = resolve(import.meta.dirname, "..", "..");
const outputDirectory = resolve(projectRoot, "src", "addon", "web", "dist");

await rm(outputDirectory, { force: true, recursive: true });
await mkdir(resolve(outputDirectory, "vendor"), { recursive: true });
await build({
  absWorkingDir: projectRoot,
  bundle: true,
  entryNames: "[name]",
  entryPoints: {
    config: "frontend/src/config/app.ts",
    editor: "frontend/src/editor/app.ts",
    "hover-preview": "frontend/src/hover-preview.ts",
    links: "frontend/src/links/app.ts",
    "new-graph": "frontend/src/graph/new-renderer.ts",
  },
  format: "iife",
  legalComments: "none",
  loader: { ".svg": "dataurl" },
  minify: false,
  outdir: outputDirectory,
  platform: "browser",
  sourcemap: "linked",
  target: ["es2020"],
});

await build({
  absWorkingDir: projectRoot,
  bundle: true,
  entryNames: "vendor/[name]",
  entryPoints: {
    d3: "frontend/src/vendor/d3.ts",
    katex: "frontend/src/vendor/katex.ts",
    pixi: "frontend/src/vendor/pixi.ts",
  },
  format: "iife",
  legalComments: "inline",
  minify: false,
  outdir: outputDirectory,
  platform: "browser",
  sourcemap: false,
  target: ["es2020"],
});

const katexDistribution = resolve(projectRoot, "frontend", "node_modules", "katex", "dist");
await cp(resolve(katexDistribution, "katex.css"), resolve(outputDirectory, "vendor", "katex.css"));
await cp(resolve(katexDistribution, "fonts"), resolve(outputDirectory, "vendor", "fonts"), { recursive: true });

// Qt SVG icons do not inherit the surrounding widget's text color.
const lucide = resolve(projectRoot, "frontend/node_modules/lucide-static");
const icons = resolve(outputDirectory, "vendor/toolbar");
await mkdir(icons, { recursive: true });
await cp(resolve(lucide, "LICENSE"), resolve(icons, "LICENSE"));
for (const name of ["chevron-left", "chevron-right", "pencil", "eye", "search", "x"]) {
  const svg = await readFile(resolve(lucide, "icons", name + ".svg"), "utf8");
  for (const [theme, color] of [["dark", "#eeeeee"], ["light", "#333333"]]) {
    await writeFile(resolve(icons, name + "-" + theme + ".svg"), svg.replaceAll("currentColor", color));
  }
}
