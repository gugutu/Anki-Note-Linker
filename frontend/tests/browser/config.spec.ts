import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

import { expect, test, type Page } from "@playwright/test";

const projectRoot = resolve(import.meta.dirname, "../../..");
const webRoot = resolve(projectRoot, "src/addon/web");

async function loadConfigPage(page: Page, language: string, useTranslations = false): Promise<void> {
  const html = await readFile(resolve(webRoot, "config.html"), "utf8");
  const defaults = JSON.parse(await readFile(resolve(webRoot, "../config.json"), "utf8")) as Record<string, unknown>;
  await page.setContent(html);
  await page.addScriptTag({
    content: `
      var isMac = true;
      var ankiLanguage = ${JSON.stringify(language)};
      var defaultConfig = ${JSON.stringify(defaults)};
      var userConfig = {
        ...defaultConfig,
        location: "right",
        positionRelativeToReviewer: "right",
        noteFieldsDisplayedInTheNoteSummary: ["Front"],
        "globalGraph-nodeDegreeSizing": "none",
        "globalGraph-nodeColor": [57, 125, 237],
        "globalGraph-highlightedNodeColor": [244, 165, 0],
        "globalGraph-tagNodeColor": [127, 199, 132],
        "globalGraph-backgroundColor": [16, 16, 32],
        splitRatio: "2:1",
        splitRatioBetweenLinksPageAndGraphPage: "1:1",
        splitRatioBetweenReviewerAndPanel: "4:1",
        linkMaxLines: 5
      };
      window.commands = [];
      function pycmd(command) { window.commands.push(command); }
      ${useTranslations ? "" : "function getTr(message) { return message; }"}
    `,
  });
  if (useTranslations) {
    await page.addScriptTag({ path: resolve(webRoot, "js/translation.js") });
  }
  await page.addScriptTag({ path: resolve(webRoot, "dist/config.js") });
}

test("config toggles zoom controls symmetrically and submits validated values", async ({ page }) => {
  await loadConfigPage(page, "en");

  await page.locator("#advancedGraphZoomSummary").click();
  await expect(page.locator("#graphZoom-normalZoomSpeed")).toBeEnabled();
  await expect(page.locator("#graphZoom-smoothZoomSpeed")).toBeDisabled();

  await page.locator("#enableSmoothGraphZoom").check();
  await expect(page.locator("#graphZoom-normalZoomSpeed")).toBeDisabled();
  await expect(page.locator("#graphZoom-smoothZoomSpeed")).toBeEnabled();
  await expect(page.locator("#showTagsInLocalGraph")).not.toBeChecked();
  await page.locator("#showTagsInLocalGraph").check();
  await expect(page.locator("#hideNoteLinkIdsInBrowser")).toBeChecked();
  await page.locator("#hideNoteLinkIdsInBrowser").uncheck();

  await page.locator("#button-ok").click();
  const command = await page.evaluate(() => window.commands?.at(-1));
  expect(command).toMatch(/^AnkiNoteLinker-config-ok/);
  expect(JSON.parse(command?.slice("AnkiNoteLinker-config-ok".length) ?? "{}")).toMatchObject({
    enableSmoothGraphZoom: true,
    showTagsInLocalGraph: true,
    hideNoteLinkIdsInBrowser: false,
    "globalGraph-defaultShowSuspended": false,
    noteFieldsDisplayedInTheNoteSummary: ["Front"],
  });
});

test("config translates advanced graph settings and dynamic controls into Chinese", async ({ page }) => {
  await loadConfigPage(page, "zh-CN", true);

  await expect(page.locator("#advancedGraphZoomSummary")).toHaveText("高级关系图缩放设置（共用）");
  await expect(page.locator("label.showTagsInLocalGraph")).toHaveText("在局部关系图中显示当前笔记的标签节点:");
  await expect(page.locator("label.hideNoteLinkIdsInBrowser")).toHaveText("隐藏浏览器列表中的笔记链接 ID:");
  await expect(page.locator("label.graphZoom-zoomInLimit")).toHaveText("放大限制:");
  await expect(page.locator("label.graphZoom-normalZoomSpeed")).toHaveText("普通缩放速度:");
  await expect(page.locator("#noteFieldsDisplayedInTheNoteSummary button")).toHaveAttribute("title", "移除字段");
  await page.locator("#advancedGraphZoomSummary").click();

  const helpMessages: string[] = [];
  page.on("dialog", async (dialog) => {
    helpMessages.push(dialog.message());
    await dialog.dismiss();
  });

  await page.locator("#graphZoom-zoomInLimit-help").click();
  await page.locator("#graphZoom-normalZoomSpeed-help").click();
  await page.locator("#enableSmoothGraphZoom").check();
  await page.locator("#graphZoom-smoothZoomSpeed-help").click();
  await page.locator("#graphZoom-smoothStepLimit-help").click();

  await expect.poll(() => helpMessages).toHaveLength(4);
  expect(helpMessages).toEqual([
    "控制关系图最多能放大到什么程度。数值越大，越适合近距离查看节点；数值越小，越早停止放大。范围：1-100。默认值：100。",
    "控制未启用平滑缩放时，每次滚动滚轮对视图缩放的影响。数值越大，缩放越快；数值越小，缩放越慢、越稳。范围：0.1-5。默认值：1。",
    "控制启用平滑缩放时，每次滚动滚轮对目标缩放的影响。数值越大，目标变化越快；数值越小，移动越柔和。范围：0.1-5。默认值：1。",
    "限制平滑模式下单次滚轮动作最多能改变多少目标缩放。数值越小，越不容易突然跳变；数值越大，快速滚动时缩放力度更强。范围：0.01-1。默认值：0.15。",
  ]);
});

test("local and global graph colors are independently configurable in collapsed sections", async ({ page }) => {
  await loadConfigPage(page, "zh-CN", true);
  const graph = page.getByRole("region", { name: "关系图", exact: true });
  const localSettings = graph.getByRole("region", { name: "局部关系图设置" });
  const globalSettings = graph.getByRole("region", { name: "全局关系图设置" });
  await expect(localSettings.locator("#showTagsInLocalGraph")).toBeVisible();
  await expect(localSettings.locator("#showGraphPageAutomatically")).toBeVisible();
  await expect(localSettings.locator("#showGraphPageInReviewerAutomatically")).toBeVisible();
  await expect(globalSettings.locator("#globalGraph-defaultShowSuspended")).toBeVisible();
  await expect(graph.locator("#advancedGraphZoomSummary")).toBeVisible();
  const local = localSettings.locator("#localGraphColorsSummary");
  const global = globalSettings.locator("#globalGraphColorsSummary");
  await expect(local).toHaveText("颜色设置");
  await expect(global).toHaveText("颜色设置");
  await expect(page.locator("#localGraph-tagNodeColor")).toBeHidden();
  await expect(page.locator("#globalGraph-tagNodeColor")).toBeHidden();
  await local.click();
  await expect(page.locator("#localGraph-tagNodeColor")).toHaveValue("#7fc784");
  await page.locator("#localGraph-tagNodeColor").fill("#aabbcc");
  await page.locator("#localGraph-backgroundColor").fill("#ffffff");
  await global.click();
  await page.locator("#globalGraph-tagNodeColor").fill("#112233");
  await page.locator("#button-ok").click();
  const command = await page.evaluate(() => window.commands?.at(-1));
  expect(JSON.parse(command?.slice("AnkiNoteLinker-config-ok".length) ?? "{}")).toMatchObject({
    "localGraph-tagNodeColor": [170, 187, 204],
    "localGraph-backgroundColor": [255, 255, 255],
    "globalGraph-tagNodeColor": [17, 34, 51],
    "globalGraph-backgroundColor": [16, 16, 32],
  });
});
