import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

test("hover requests a native preview only after dwelling and allows pointer transfer", async ({ page }) => {
  await page.setContent(`
    <script>window.commands=[]; function pycmd(cmd){commands.push(cmd)}</script>
    <div id="qa"><a class="noteLink" data-anl-nid="1234567890123"><b>First</b> note</a></div>
  `);
  await page.addScriptTag({ path: resolve(import.meta.dirname, "../../../src/addon/web/dist/hover-preview.js") });
  const link = page.locator("b");
  const commands = () => page.evaluate(() => window.commands);
  await link.hover();
  await page.mouse.move(400, 200);
  await page.waitForTimeout(450);
  expect(await commands()).toEqual([]);
  const open = "AnkiNoteLinker-hoverPreview1234567890123";
  await link.hover();
  await expect.poll(commands).toEqual([open]);
  await page.mouse.move(400, 200);
  await expect.poll(commands).toEqual([open, "AnkiNoteLinker-hoverLeave"]);
  await link.hover();
  await expect.poll(commands).toHaveLength(3);
  await page.keyboard.press("Escape");
  await expect.poll(commands).toHaveLength(4);
  await page.mouse.move(400, 200);
  await link.hover();
  await expect.poll(commands).toHaveLength(5);
  await page.locator("#qa").evaluate((el) => el.replaceChildren());
  await expect.poll(commands).toEqual([
    open, "AnkiNoteLinker-hoverLeave", open, "AnkiNoteLinker-hoverClose", open, "AnkiNoteLinker-hoverClose",
  ]);
});
