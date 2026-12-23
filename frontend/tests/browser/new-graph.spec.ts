import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

import { expect, test, type Page } from "@playwright/test";
import type { Application, GraphicsContext } from "pixi.js";
import type { GraphNode } from "../../src/graph/types";

declare global {
  interface Window {
    graphTestApp?: Application;
    oldGraphContexts?: GraphicsContext[];
    oldGraphParticles?: import("pixi.js").Graphics[];
    oldGraphParticleContext?: GraphicsContext;
  }
}

const projectRoot = resolve(import.meta.dirname, "../../..");
const testNodeId = 123;

async function initializeNewGraph(
  page: Page, inspectRenderer = false, smoothZoom = false, context = "GLOBAL_GRAPH",
  failure?: "unsupported" | "init" | "both",
): Promise<void> {
  const webRoot = resolve(projectRoot, "src/addon/web");
  const html = await readFile(resolve(webRoot, "newGraph.html"), "utf8");
  await page.setContent(html);
  await page.addScriptTag({
    content: `
      var ankiContext = ${JSON.stringify(context)};
      var isMac = false;
      var enableImagePreview = true;
      var enableSmoothGraphZoom = ${String(smoothZoom)};
      var graphZoomConfig = {};
      window.commands = [];
      function getTr(message) { return message; }
      function pycmd(command) { window.commands.push(command); }
      function renderMathInElement() {}
    `,
  });
  await page.addScriptTag({ path: resolve(webRoot, "dist/vendor/d3.js") });
  await page.addScriptTag({ path: resolve(webRoot, "dist/vendor/pixi.js") });
  if (failure) {
    await page.evaluate((mode) => {
      Object.defineProperty(navigator, "gpu", { get() {
        window.commands?.push("unexpected WebGPU probe");
        return undefined;
      } });
      if (mode === "unsupported") {
        Reflect.set(window, "pycmd", undefined);
        Object.defineProperty(window, "WebGLRenderingContext", { value: undefined });
      } else {
        PIXI.WebGLRenderer.prototype.init = () => {
          window.commands?.push("WebGL init");
          return Promise.reject(new Error("WebGL context creation failed"));
        };
      }
      if (mode === "both") {
        PIXI.CanvasRenderer.prototype.init = () => {
          window.commands?.push("Canvas init");
          return Promise.reject(new Error("Canvas context creation failed"));
        };
      }
    }, failure);
  }
  if (inspectRenderer) {
    await page.evaluate(() => {
      const initialize: Application["init"] = Reflect.get(PIXI.Application.prototype, "init");
      PIXI.Application.prototype.init = async function (this: Application, options) {
        await initialize.call(this, options);
        window.graphTestApp = this;
      };
    });
  }
  await page.addScriptTag({ path: resolve(webRoot, "dist/new-graph.js") });
  await expect(page.locator(failure === "both" ? "[role=alert]" : "canvas")).toBeVisible();
}

for (const context of ["EDIT_CURRENT", "REVIEWER", "GLOBAL_GRAPH"]) {
  test(`${context} shows a settings shortcut only on local graphs`, async ({ page }) => {
    await page.setViewportSize({ width: 240, height: 300 });
    await initializeNewGraph(page, false, false, context);
    const button = page.getByRole("button", { name: "Local Graph Settings" });
    if (context === "GLOBAL_GRAPH") {
      await expect(button).toHaveCount(0);
      return;
    }
    await expect(button).toHaveCSS("width", "22px");
    await expect(button).toHaveCSS("height", "22px");
    await expect(button).toHaveCSS("right", "8px");
    await expect(button).toHaveCSS("top", "8px");
    expect(await button.evaluate((el) => getComputedStyle(el, "::before").maskImage)).toContain("data:image/svg");
    await button.click();
    expect(await page.evaluate(() => window.commands?.at(-1))).toBe("AnkiNoteLinker-openLocalSettings");
  });
}

async function loadSingleNode(page: Page): Promise<{ x: number; y: number }> {
  await page.evaluate(async (nodeId) => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [{ id: nodeId, mainField: "Node", type: "normal", x: 0, y: 0, vx: 0, vy: 0 }],
      [],
      false,
      false,
    );
  }, testNodeId);
  await expect(page.locator(".circleText")).toHaveCount(1);
  const canvas = await page.locator("canvas").boundingBox();
  if (canvas === null) {
    throw new Error("Graph canvas has no bounding box.");
  }
  return { x: canvas.x + canvas.width / 2, y: canvas.y + canvas.height / 2 };
}

async function checkEdgeTitles(page: Page, context: string): Promise<void> {
  await initializeNewGraph(page, false, false, context);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "A", type: "me", x: -100, y: 0, fx: -100, fy: 0 },
        { id: 2, mainField: "B", type: "child", x: 100, y: 0, fx: 100, fy: 0 },
        { id: 3, mainField: "C", type: "child", x: 0, y: 120, fx: 0, fy: 120 },
      ],
      [
        { source: 1, target: 2, title: "<b>Forward</b>" },
        { source: 2, target: 1, title: "Back" },
        { source: 1, target: 3, title: "<img src='test.png'>" },
      ],
      true, false,
    );
  });
  const titles = page.locator(".edgeTitle");
  await expect(titles).toHaveText(["Forward", "Back"]);
  await expect(titles.first()).toHaveCSS("pointer-events", "none");
  const styles = await page.evaluate(() => {
    const nodeLabel = document.querySelector(".circleText");
    const edgeLabel = document.querySelector(".edgeTitle");
    if (!nodeLabel || !edgeLabel) throw new Error("Missing graph labels");
    const node = getComputedStyle(nodeLabel);
    const edge = getComputedStyle(edgeLabel);
    return { node: node.color, edge: edge.color, ratio: parseFloat(edge.fontSize) / parseFloat(node.fontSize) };
  });
  expect(styles.edge).toBe(styles.node);
  expect(styles.ratio).toBeCloseTo(0.9);
  expect(await titles.evaluateAll(([a, b]) => a !== undefined && b !== undefined
    && a.getBoundingClientRect().bottom < b.getBoundingClientRect().top)).toBe(true);
  await loadSingleNode(page);
  await expect(titles).toHaveCount(0);
}

for (const context of ["GLOBAL_GRAPH", "REVIEWER"]) {
  test(`${context} separates reciprocal titles and clears them on refresh`, async ({ page }) => {
    await checkEdgeTitles(page, context);
  });
}

test("new graph initializes with WebGL and renders supplied nodes", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await initializeNewGraph(page, true);
  expect(await page.evaluate(() => window.graphTestApp?.renderer.type === PIXI.RendererType.WEBGL)).toBe(true);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "First", type: "normal" },
        { id: 2, mainField: "Second", type: "highlight" },
      ],
      [{ source: 1, target: 2 }],
      true,
      true,
    );
  });

  await expect(page.locator(".circleText")).toHaveCount(2);
  await expect.poll(async () => page.evaluate(() => {
    const source = document.querySelector("canvas");
    if (source === null) return 0;
    const sample = document.createElement("canvas");
    sample.width = source.width;
    sample.height = source.height;
    const context = sample.getContext("2d");
    if (context === null) return 0;
    context.drawImage(source, 0, 0);
    const pixels = context.getImageData(0, 0, sample.width, sample.height).data;
    let changed = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index] !== 16 || pixels[index + 1] !== 16 || pixels[index + 2] !== 32) changed += 1;
    }
    return changed;
  })).toBeGreaterThan(50);
  expect(await page.evaluate(() => window.commands)).toEqual([]);
  expect(await page.evaluate(() => {
    const canvas = document.querySelector("canvas");
    return canvas === null ? 0 : canvas.width / canvas.clientWidth;
  })).toBe(1.5);
  expect(errors).toEqual([]);
});

for (const failure of ["unsupported", "init"] as const) {
  test(`Canvas draws and handles input after WebGL failure: ${failure}`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await initializeNewGraph(page, true, false, "GLOBAL_GRAPH", failure);
    if (failure === "unsupported") {
      await loadSingleNode(page);
      await page.evaluate(() => {
        Reflect.set(window, "pycmd", (command: string) => window.commands?.push(command));
      });
    }
    const center = await loadSingleNode(page);
    await expect(page.locator("canvas")).toHaveCount(1);
    await expect.poll(() => page.evaluate(() => {
      const canvas = document.querySelector("canvas");
      if (!canvas) return [];
      const pixel = canvas.getContext("2d")?.getImageData(canvas.width / 2, canvas.height / 2, 1, 1);
      return [canvas.width / canvas.clientWidth, ...pixel?.data ?? []];
    })).toEqual([1.5, 57, 125, 237, 255]);
    await page.mouse.click(center.x, center.y);
    await page.mouse.wheel(0, -120);
    await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.scale.x)).toBeGreaterThan(1);
    expect(await page.evaluate(() => window.commands)).toEqual([
      ...(failure === "init" ? ["WebGL init"] : []),
      "AnkiNoteLinker-canvasRenderer",
      "AnkiNoteLinker-openNoteInPreviewer123",
    ]);
    expect(errors).toEqual([]);
  });
}

test("graph displays a stable error when neither backend initializes", async ({ page }) => {
  await initializeNewGraph(page, false, false, "REVIEWER", "both");
  await page.evaluate(() => window.AnkiNoteLinkerNewGraph.reloadPage([], [], false));
  await expect(page.getByRole("alert")).toContainText("Unable to display the graph");
  await expect(page.locator("canvas")).toHaveCount(0);
  expect(await page.evaluate(() => window.commands)).toEqual(["WebGL init", "Canvas init"]);
});

test("reviewer graph renders and searches tags, then removes them when the note changes", async ({ page }) => {
  await initializeNewGraph(page, true, false, "REVIEWER");
  const tag = "topic::nested";
  await page.evaluate(async (tagName) => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "Current note", type: "me", fx: 0, fy: 0 },
        { id: tagName, mainField: tagName, type: "tag", fx: 100, fy: 0 },
      ],
      [{ source: tagName, target: 1 }],
      true,
      false,
    );
  }, tag);
  await expect(page.locator(".circleText")).toHaveCount(2);
  await expect(page.locator(".circleText").filter({ hasText: tag })).toBeVisible();
  const point = await page.evaluate(() => {
    const circle = window.graphTestApp?.stage.children.at(-1);
    if (circle === undefined) throw new Error("Tag node was not rendered.");
    const position = circle.toGlobal({ x: 0, y: 0 });
    return { x: position.x, y: position.y };
  });
  await page.mouse.move(point.x, point.y);
  await expect(page.locator(".label")).toHaveText(tag);
  await page.mouse.click(point.x, point.y);
  await expect.poll(() => page.evaluate(() => window.commands)).toEqual([`AnkiNoteLinker-tagSearch${tag}`]);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [{ id: 2, mainField: "Next note", type: "me", fx: 0, fy: 0 }], [], true, false,
    );
  });
  await expect(page.locator(".circleText")).toHaveCount(1);
  await expect(page.locator(".circleText")).toHaveText("Next note");
});

test("local graph applies independent node colors and background", async ({ page }) => {
  await initializeNewGraph(page, true, false, "REVIEWER");
  const colors = await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "Current", type: "me" },
        { id: 2, mainField: "Forward", type: "child" },
        { id: 3, mainField: "Backlink", type: "parent" },
        { id: 4, mainField: "Both", type: "parent child" },
        { id: "tag", mainField: "tag", type: "tag" },
      ], [], true, false, null, null, "#00ff00", [255, 255, 255], "none",
      { current: [100, 150, 200], forward: "#ff0000", backlink: "#0000ff" },
    );
    return window.graphTestApp?.stage.children.map((circle) => (
      circle instanceof PIXI.Graphics
        ? circle.context.instructions.flatMap((instruction) => instruction.action === "fill" ? [instruction.data.style.color] : [])
        : []
    ));
  });
  expect(colors).toEqual([[0x5078a0, 0x6496c8], [0xff0000], [0x0000ff], [0x0000ff, 0xff0000], [0x00ff00]]);
  await expect(page.locator("html")).toHaveCSS("--circleText-color", "#000");
  await expect.poll(() => page.evaluate(() => {
    const app = window.graphTestApp;
    if (app === undefined) return [];
    app.render();
    const sample = document.createElement("canvas");
    sample.getContext("2d")?.drawImage(app.canvas, 0, 0);
    return Array.from(sample.getContext("2d")?.getImageData(0, 0, 1, 1).data ?? []);
  })).toEqual([255, 255, 255, 255]);
});

test("graph refreshes release old GPU contexts and keep the replacement graph usable", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await initializeNewGraph(page, true);
  for (let index = 0; index < 5; index += 1) {
    await page.evaluate(async () => {
      const app = window.graphTestApp;
      if (app === undefined) throw new Error("Graph application was not captured");
      window.oldGraphContexts = [...new Set(app.stage.children.flatMap((child) => (
        child instanceof PIXI.Graphics
          ? [child.context]
          : child.children.filter((item): item is import("pixi.js").Graphics => item instanceof PIXI.Graphics)
            .map((item) => item.context)
      )))];
      await window.AnkiNoteLinkerNewGraph.reloadPage(
        [
          { id: 1, mainField: "First", type: "normal", fx: 0, fy: 0 },
          { id: 2, mainField: "Second", type: "normal", fx: 100, fy: 0 },
        ],
        [{ source: 1, target: 2 }],
        false,
        false,
      );
    });
    expect(await page.evaluate(() => window.oldGraphContexts?.every((context) => context.destroyed))).toBe(true);
    await expect(page.locator(".circleText")).toHaveCount(2);
  }
  const canvas = await page.locator("canvas").boundingBox();
  if (canvas === null) throw new Error("Graph canvas has no bounding box");
  await page.mouse.click(canvas.x + canvas.width / 2, canvas.y + canvas.height / 2);
  await expect.poll(() => page.evaluate(() => window.commands)).toEqual(["AnkiNoteLinker-openNoteInPreviewer1"]);
  expect(errors).toEqual([]);
});

test("large graphs recreate visible labels after zooming out and back in", async ({ page }) => {
  await initializeNewGraph(page, true);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "Visible", type: "normal", fx: 0, fy: 0 },
        ...Array.from({ length: 1000 }, (_, index) => ({
          id: index + 2, mainField: "Outside viewport", type: "normal", fx: 10000 + index * 100, fy: 0,
        })),
      ],
      [],
      false,
      false,
    );
  });
  await expect(page.locator(".circleText")).toHaveCount(1);
  await page.evaluate(() => { window.graphTestApp?.stage.scale.set(0.1); });
  await expect(page.locator(".circleText")).toHaveCount(0);
  await page.evaluate(() => { window.graphTestApp?.stage.scale.set(1); });
  await expect(page.locator(".circleText")).toHaveCount(1);
  await expect(page.locator(".circleText")).toHaveText("Visible");
});

test("link particles reuse their objects without accumulating listeners across zoom changes", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await initializeNewGraph(page, true);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "First", type: "normal", fx: -100, fy: 0 },
        { id: 2, mainField: "Second", type: "normal", fx: 100, fy: 0 },
      ],
      [{ source: 1, target: 2 }],
      false,
    );
  });
  for (let index = 0; index < 5; index += 1) {
    await page.evaluate(() => { window.graphTestApp?.stage.scale.set(1); });
    await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children[0]?.children.length)).toBe(4);
    await page.evaluate(() => {
      const container = window.graphTestApp?.stage.children[0];
      if (container === undefined) throw new Error("Missing link graphics");
      const particles = container.children.slice(1)
        .filter((child): child is import("pixi.js").Graphics => child instanceof PIXI.Graphics);
      const context = particles[0]?.context;
      if (context === undefined) throw new Error("Missing particle context");
      window.oldGraphParticles = particles;
      window.oldGraphParticleContext = context;
      window.graphTestApp?.stage.scale.set(0.1);
    });
    await expect.poll(() => page.evaluate(() => window.oldGraphParticles?.every((particle) => !particle.renderable))).toBe(true);
    expect(await page.evaluate(() => window.oldGraphParticles?.every((particle) => !particle.destroyed))).toBe(true);
    expect(await page.evaluate(() => window.oldGraphParticleContext?.destroyed)).toBe(false);
    expect(await page.evaluate(() => window.oldGraphParticleContext?.listenerCount("update"))).toBe(3);
  }
  await page.evaluate(() => { window.graphTestApp?.stage.scale.set(1); });
  await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children[0]?.children.length)).toBe(4);
  expect(await page.evaluate(() => {
    const particle = window.graphTestApp?.stage.children[0]?.children[1];
    return particle === window.oldGraphParticles?.[0]
      && particle instanceof PIXI.Graphics && particle.context === window.oldGraphParticleContext;
  })).toBe(true);
  expect(await page.evaluate(() => window.oldGraphParticleContext?.listenerCount("update"))).toBe(3);
  await expect(page.locator(".circleText")).toHaveCount(2);
  expect(errors).toEqual([]);
});

test("long-hidden particles shrink to a bounded pool and still render after reuse", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await initializeNewGraph(page, true);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "First", type: "normal", fx: -100, fy: 0 },
        { id: 2, mainField: "Second", type: "normal", fx: 100, fy: 0 },
      ],
      Array.from({ length: 300 }, () => ({ source: 1, target: 2 })),
      false,
    );
    window.graphTestApp?.stage.scale.set(1);
  });
  await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children
    .filter((child) => !(child instanceof PIXI.Graphics))
    .every((container) => container.children.length === 4))).toBe(true);
  for (let cycle = 0; cycle < 3; cycle += 1) {
    await page.evaluate(() => {
      const containers = window.graphTestApp?.stage.children.filter((child) => !(child instanceof PIXI.Graphics));
      if (containers === undefined) throw new Error("Missing link graphics");
      window.oldGraphParticles = containers.flatMap((container) => container.children.slice(1))
        .filter((child): child is import("pixi.js").Graphics => child instanceof PIXI.Graphics);
      window.oldGraphContexts = [...new Set(window.oldGraphParticles.map((particle) => particle.context))];
      window.graphTestApp?.stage.scale.set(0.1);
    });
    await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children
      .filter((child) => !(child instanceof PIXI.Graphics))
      .every((container) => container.children.length === 1)), { timeout: 10000 }).toBe(true);
    expect(await page.evaluate(() => window.oldGraphParticles?.filter((particle) => !particle.destroyed).length)).toBe(384);
    expect(await page.evaluate(() => window.oldGraphContexts?.reduce((sum, context) => sum + context.listenerCount("update"), 0))).toBe(384);
    await page.evaluate(() => { window.graphTestApp?.stage.scale.set(1); });
    await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children
      .filter((child) => !(child instanceof PIXI.Graphics))
      .every((container) => container.children.length === 4))).toBe(true);
    await expect(page.locator(".circleText")).toHaveCount(2);
  }
  await page.evaluate(async () => { await window.AnkiNoteLinkerNewGraph.reloadPage([], [], false); });
  expect(await page.evaluate(() => window.oldGraphParticles?.every((particle) => particle.destroyed))).toBe(true);
  expect(await page.evaluate(() => window.oldGraphContexts?.every((context) => context.destroyed && context.listenerCount("update") === 0))).toBe(true);
  expect(errors).toEqual([]);
});

test("shared node listeners keep hover labels attached to the correct node", async ({ page }) => {
  await initializeNewGraph(page, true);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [
        { id: 1, mainField: "First node", type: "normal", fx: -100, fy: 0 },
        { id: 2, mainField: "Second node", type: "normal", fx: 100, fy: 0 },
      ],
      [],
      false,
    );
  });
  await expect(page.locator(".circleText")).toHaveCount(2);
  const points = await page.evaluate(() => window.graphTestApp?.stage.children.map((circle) => {
    const point = circle.toGlobal({ x: 0, y: 0 });
    return { x: point.x, y: point.y };
  }));
  const first = points?.[0];
  const second = points?.[1];
  if (first === undefined || second === undefined) throw new Error("Graph nodes were not captured");
  await page.mouse.move(first.x, first.y);
  await expect(page.locator(".label")).toHaveText("First node");
  await page.mouse.move(second.x, second.y);
  await expect(page.locator(".label")).toHaveText("Second node");
  await page.mouse.move(second.x, second.y + 100);
  await expect(page.locator(".label")).toHaveCount(0);
});

test("stationary labels do not rewrite inline styles on every animation frame", async ({ page }) => {
  await initializeNewGraph(page);
  await page.evaluate(async () => {
    await window.AnkiNoteLinkerNewGraph.reloadPage(
      [{ id: 1, mainField: "Stationary", type: "normal", fx: 0, fy: 0 }],
      [],
      false,
    );
  });
  await expect(page.locator(".circleText")).toHaveText("Stationary");
  const mutations = await page.evaluate(async () => {
    const text = document.querySelector(".circleText");
    if (text === null) throw new Error("Missing graph label");
    let writes = 0;
    const observer = new MutationObserver((records) => { writes += records.length; });
    observer.observe(text, { attributes: true, attributeFilter: ["style"] });
    for (let frame = 0; frame < 10; frame += 1) {
      await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()));
    }
    writes += observer.takeRecords().length;
    observer.disconnect();
    return writes;
  });
  expect(mutations).toBe(0);
});

test("dense and sparse refresh paths keep correct degrees and reset old counts", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await initializeNewGraph(page, true);
  for (const dense of [true, false, true]) {
    await page.evaluate(async (dense) => {
      await window.AnkiNoteLinkerNewGraph.reloadPage(
        [
          { id: 1, mainField: "First", type: "normal", fx: -200, fy: 0 },
          { id: 2, mainField: "Second", type: "normal", fx: 0, fy: 0 },
          { id: "tag", mainField: "Tag", type: "tag", fx: 200, fy: 0 },
        ],
        dense ? [
          ...Array.from({ length: 16 }, () => ({ source: 1, target: 2 })),
          ...Array.from({ length: 8 }, () => ({ source: "tag", target: 1 })),
        ] : [],
        false, false, null, null, null, null, "all",
      );
    }, dense);
    const degrees = await page.evaluate(() => window.graphTestApp?.stage.children
      .filter((child) => child instanceof PIXI.Graphics)
      .map((child) => {
        const node = Reflect.get(child, "graphNode") as GraphNode;
        return { id: node.id, outgoing: node.outDegree, incoming: node.inDegree, degree: node.degree, radius: node.renderRadius };
      }));
    expect(degrees).toEqual(dense ? [
      { id: 1, outgoing: 16, incoming: 8, degree: 24, radius: 80 },
      { id: 2, outgoing: 0, incoming: 16, degree: 16, radius: 80 },
      { id: "tag", outgoing: 8, incoming: 0, degree: 8, radius: 68 },
    ] : [
      { id: 1, outgoing: 0, incoming: 0, degree: 0, radius: 20 },
      { id: 2, outgoing: 0, incoming: 0, degree: 0, radius: 20 },
      { id: "tag", outgoing: 0, incoming: 0, degree: 0, radius: 20 },
    ]);
  }
  expect(errors).toEqual([]);
});

for (const context of ["GLOBAL_GRAPH", "EDIT_CURRENT", "REVIEWER"]) {
  test(`${context} opens notes in the browser without changing drag behavior`, async ({ page }) => {
    await initializeNewGraph(page, false, false, context);
    const { x, y } = await loadSingleNode(page);
    await page.mouse.click(x, y, { button: "middle" });
    await page.keyboard.down("Control");
    await page.mouse.click(x, y);
    await page.keyboard.up("Control");
    await page.evaluate(() => { Reflect.set(window, "isMac", true); });
    await page.keyboard.down("Meta");
    await page.mouse.click(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 25, y, { steps: 5 });
    await page.mouse.up();
    await page.keyboard.up("Meta");
    expect(await page.evaluate(() => window.commands)).toEqual(
      Array<string>(3).fill("AnkiNoteLinker-openNoteInBrowser123"),
    );
  });
}

for (const interaction of [
  { button: "left", command: `AnkiNoteLinker-openNoteInPreviewer${String(testNodeId)}` },
  { button: "right", command: `AnkiNoteLinker-openNoteInNewEditor${String(testNodeId)}` },
] as const) {
  test(`${interaction.button} click tolerates small pointer movement`, async ({ page }) => {
    await initializeNewGraph(page);
    const point = await loadSingleNode(page);

    await page.mouse.move(point.x, point.y);
    await page.mouse.down({ button: interaction.button });
    await page.mouse.move(point.x + 3, point.y);
    await page.mouse.up({ button: interaction.button });

    await expect.poll(() => page.evaluate(() => window.commands)).toEqual([interaction.command]);
  });

  test(`${interaction.button} button drags a node without opening it`, async ({ page }) => {
    await initializeNewGraph(page);
    const point = await loadSingleNode(page);
    const nodeText = page.locator(".circleText");
    const initialLeft = Number.parseFloat(await nodeText.evaluate((element) => element.style.left));

    await page.mouse.move(point.x, point.y);
    await page.mouse.down({ button: interaction.button });
    await page.mouse.move(point.x + 20, point.y);
    await expect.poll(async () => (
      Number.parseFloat(await nodeText.evaluate((element) => element.style.left))
    )).toBeGreaterThan(initialLeft + 10);
    await page.mouse.up({ button: interaction.button });

    expect(await page.evaluate(() => window.commands)).toEqual([]);
  });
}

test("reloading the graph releases a node held by an active drag", async ({ page }) => {
  await initializeNewGraph(page, true);
  const point = await loadSingleNode(page);
  await page.mouse.move(point.x, point.y);
  await page.mouse.down();
  await page.mouse.move(point.x + 120, point.y);
  await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children[0]?.x ?? 0)).toBeGreaterThan(80);

  await loadSingleNode(page);
  await page.mouse.up();
  await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.children[0]?.x ?? Infinity))
    .toBeLessThan(70);
  expect(await page.evaluate(() => window.commands)).toEqual([]);
});

for (const smooth of [false, true]) {
  for (const button of ["left", "right"] as const) {
    test(`${button} node drag stays anchored through ${smooth ? "smooth" : "normal"} zoom`, async ({ page }) => {
      await initializeNewGraph(page, true, smooth);
      const point = await loadSingleNode(page);
      const nodePosition = () => page.evaluate(() => {
        const stage = window.graphTestApp?.stage;
        const circle = stage?.children.find((child) => child instanceof PIXI.Graphics);
        if (stage === undefined || circle === undefined) throw new Error("Missing node");
        return { x: stage.x + circle.x * stage.scale.x, y: stage.y + circle.y * stage.scale.y };
      });
      await page.mouse.move(point.x + 8, point.y + 5);
      await page.mouse.down({ button });
      await page.mouse.move(point.x + 38, point.y + 15);
      await expect.poll(async () => (await nodePosition()).x).toBeCloseTo(point.x + 30, 0);
      const before = await nodePosition();
      const scale = await page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0);
      await page.mouse.wheel(0, -120);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0)).toBeGreaterThan(scale);
      // Move while the smooth animation is still running.
      await page.mouse.move(point.x + 58, point.y + 25);
      await page.waitForTimeout(500);
      await expect.poll(async () => (await nodePosition()).x).toBeCloseTo(before.x + 20, 0);
      await expect.poll(async () => (await nodePosition()).y).toBeCloseTo(before.y + 10, 0);
      const enlargedScale = await page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0);
      await page.mouse.wheel(0, 120);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0)).toBeLessThan(enlargedScale);
      await page.waitForTimeout(500);
      await expect.poll(async () => (await nodePosition()).x).toBeCloseTo(before.x + 20, 0);
      await page.mouse.up({ button });
      expect(await page.evaluate(() => window.commands)).toEqual([]);
    });

    test(`${button} canvas drag stays continuous through ${smooth ? "smooth" : "normal"} zoom`, async ({ page }) => {
      await initializeNewGraph(page, true, smooth);
      await loadSingleNode(page);
      await page.mouse.move(80, 80);
      await page.mouse.down({ button });
      await page.mouse.move(110, 90);
      const scale = await page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0);
      await page.mouse.wheel(0, -120);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0)).toBeGreaterThan(scale);
      await page.mouse.move(130, 100);
      await page.waitForTimeout(500);
      const before = await page.evaluate(() => ({ x: window.graphTestApp?.stage.x ?? 0, y: window.graphTestApp?.stage.y ?? 0 }));
      await page.mouse.move(150, 110);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.x ?? 0)).toBeCloseTo(before.x + 20, 0);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.y ?? 0)).toBeCloseTo(before.y + 10, 0);
      const enlargedScale = await page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0);
      await page.mouse.wheel(0, 120);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.scale.x ?? 0)).toBeLessThan(enlargedScale);
      await page.waitForTimeout(500);
      const shrunk = await page.evaluate(() => ({ x: window.graphTestApp?.stage.x ?? 0, y: window.graphTestApp?.stage.y ?? 0 }));
      await page.mouse.move(170, 120);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.x ?? 0)).toBeCloseTo(shrunk.x + 20, 0);
      await expect.poll(() => page.evaluate(() => window.graphTestApp?.stage.y ?? 0)).toBeCloseTo(shrunk.y + 10, 0);
      await page.mouse.up({ button });
      expect(await page.evaluate(() => window.commands)).toEqual([]);
    });
  }
}
