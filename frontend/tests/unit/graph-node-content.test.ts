import { describe, expect, it } from "vitest";

import { prepareNodeContent } from "../../src/graph/node-content";
import type { GraphNode } from "../../src/graph/types";

describe("graph node content", () => {
  it("treats tag names as literal text instead of note HTML", () => {
    const tag = "topic::<img>&lt;";
    const node: GraphNode = { id: tag, mainField: tag, type: "tag" };
    prepareNodeContent(node, true, "http://127.0.0.1/", "Invalid note");
    expect(node.renderText).toBe(tag);
    expect(node.imageSrc).toBeUndefined();
  });

  it("clears a stale image when the replacement field is plain text", () => {
    const node: GraphNode = {
      id: 1,
      imageSrc: "http://127.0.0.1/old.png",
      mainField: "updated",
      type: "normal",
    };

    prepareNodeContent(node, true, "http://127.0.0.1/", "Invalid note");

    expect(node.imageSrc).toBeUndefined();
    expect(node.renderText).toBe("updated");
  });

  it("marks missing notes without attempting HTML processing", () => {
    const node: GraphNode = { id: 1, mainField: null, type: "normal" };

    prepareNodeContent(node, true, "http://127.0.0.1/", "Invalid note");

    expect(node.type).toBe("invalid");
    expect(node.renderText).toBe("Invalid note");
  });
});
