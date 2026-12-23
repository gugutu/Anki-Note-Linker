import type {
  FederatedPointerEvent,
  FederatedWheelEvent,
  Graphics,
  Ticker,
} from "pixi.js";
import type { Simulation } from "d3-force";
import settingsIcon from "lucide-static/icons/settings.svg";
import { browserModifier } from "../shared/navigation";

import { CenterAnimation, ZoomAnimation } from "./animations";
import { applyGraphBackground, currentNodeColors, DEFAULT_BACKGROUND, normalizeRgbColor, type LocalNodeColors } from "./appearance";
import { preserveNodePosition } from "./content";
import {
  linkDistance,
  nodeChargeStrength,
  nodeCollisionRadius,
  nodeRadius,
  normalizeDegreeSizingMode,
  updateNodeDegreeSizing,
} from "./degree-sizing";
import { createNodeLabel, positionLabel, renderGraphMath } from "./labels";
import { prepareEdgeTitles } from "./edge-titles";
import { prepareNodeContent } from "./node-content";
import { DEFAULT_NODE_COLORS, type NodeColors } from "./node-graphics";
import { GraphScene, isResolvedLink, type NodeInteractionHandlers } from "./scene";
import { releaseReplacedForces, type GraphSimulationLink as D3Link } from "./simulation";
import type {
  GraphConnection,
  GraphNode,
  NodeDegreeSizingMode,
  NodeId,
} from "./types";
import { normalizeZoomConfig } from "./zoom";
import { createPointTransform, ViewportBoundary } from "./viewport";

const NODE_DRAG_THRESHOLD = 4;
const MIN_LINKS_PER_NODE_FOR_INDEX_REUSE = 8;

interface NodePointerGesture {
  button: 0 | 2;
  browse: boolean;
  dragGapX: number;
  dragGapY: number;
  dragging: boolean;
  node: GraphNode;
  pointerId: number;
  startX: number;
  startY: number;
}

export interface NewGraphBrowserApi {
  focusNode(nodeId: NodeId): void;
  reloadPage(
    nodes: GraphNode[],
    connections: GraphConnection[],
    resetCenter: boolean,
    adaptScale?: boolean,
    normalColor?: string | null,
    highlightColor?: string | null,
    tagColor?: string | null,
    backgroundColor?: number[] | null,
    degreeSizing?: string,
    localColors?: LocalNodeColors,
  ): Promise<void>;
}

function coordinate(value: number | undefined): number {
  return value ?? 0;
}

class PixiGraphRenderer implements NewGraphBrowserApi {
  private readonly app = new PIXI.Application();
  private readonly centerAnimation = new CenterAnimation((x, y) => {
    this.app.stage.x = x;
    this.app.stage.y = y;
    this.boundary.update();
  });
  private readonly initialization: Promise<boolean>;
  private readonly scene: GraphScene;
  private readonly simulation: Simulation<GraphNode, D3Link>;
  private readonly transform = createPointTransform(this.app.stage);
  private readonly boundary = new ViewportBoundary(this.app.stage, this.transform);
  private readonly zoomConfig = normalizeZoomConfig(graphZoomConfig);
  private readonly zoomAnimation = new ZoomAnimation(
    {
      apply: (scale, eventX, eventY) => this.applyZoomAt(scale, eventX, eventY),
      currentScale: () => this.app.stage.scale.x,
    },
    this.zoomConfig,
    enableSmoothGraphZoom,
  );

  private degreeSizing: NodeDegreeSizingMode = "none";
  private canvasHintPending = false;
  private draggingCanvas = false;
  private label: HTMLDivElement | null = null;
  private lastWindowHeight: number | null = null;
  private lastWindowWidth: number | null = null;
  private links: GraphConnection[] = [];
  private needAdaptScale = true;
  private nodeColors: NodeColors = { ...DEFAULT_NODE_COLORS };
  private nodeGesture: NodePointerGesture | null = null;
  private nodes: GraphNode[] = [];
  private pointerX = 0;
  private pointerY = 0;
  private stageDragGapX = 0;
  private stageDragGapY = 0;

  constructor() {
    const textContainer = document.querySelector<HTMLElement>("#texts");
    if (textContainer === null) {
      throw new Error("The graph text container is missing.");
    }
    this.scene = new GraphScene(this.app, textContainer, this.boundary, this.transform);
    this.simulation = d3.forceSimulation<GraphNode>(this.nodes)
      .force("x", d3.forceX<GraphNode>(0).strength(0.06))
      .force("y", d3.forceY<GraphNode>(0).strength(0.06))
      .force("center", null)
      .velocityDecay(0.3);
    this.applySimulationForces();
    this.initialization = this.startGraph().catch((error: unknown) => {
      this.simulation.stop();
      console.error("Graph initialization failed.", error);
      const message = document.createElement("p");
      message.setAttribute("role", "alert");
      message.textContent = getTr("Unable to display the graph. Try changing the video driver in Anki preferences and restarting Anki.");
      const detail = document.createElement("code");
      detail.textContent = String(error);
      message.append(document.createElement("br"), detail);
      document.body.replaceChildren(message);
      return false;
    });
  }

  private async startGraph(): Promise<boolean> {
    const options = {
      antialias: true,
      autoDensity: true,
      background: "rgb(16, 16, 32)",
      height: window.innerHeight,
      resolution: 1.5,
      width: window.innerWidth,
    };
    // Single-item lists prevent Pixi from implicitly probing WebGPU in QtWebEngine.
    let useCanvas = !PIXI.isWebGLSupported();
    if (!useCanvas) {
      try {
        await this.app.init({ ...options, preference: ["webgl"] });
      } catch (error) {
        // Pixi assigns the renderer before starting plugins. Never initialize plugins twice.
        if (this.app.renderer instanceof PIXI.WebGLRenderer) throw error;
        console.warn("WebGL initialization failed; retrying with Canvas 2D.", error);
        useCanvas = true;
      }
    }
    if (useCanvas) {
      await this.app.init({ ...options, preference: ["canvas"] });
    }
    this.initializePixi();
    this.canvasHintPending = useCanvas;
    return true;
  }

  async reloadPage(
    newNodes: GraphNode[],
    connections: GraphConnection[],
    resetCenter: boolean,
    adaptScale = false,
    normalColor: string | null = null,
    highlightColor: string | null = null,
    tagColor: string | null = null,
    backgroundColor: number[] | null = DEFAULT_BACKGROUND,
    degreeSizing = "none",
    localColors?: LocalNodeColors,
  ): Promise<void> {
    if (!await this.initialization) {
      return;
    }
    while (window.innerHeight === 0 || window.innerWidth === 0) {
      await new Promise<void>((resolve) => window.setTimeout(resolve, 20));
    }

    // The replacement scene must not inherit a temporary drag pin.
    this.releaseNodeGesture();
    applyGraphBackground(this.app, normalizeRgbColor(backgroundColor));
    this.nodeColors = {
      ...DEFAULT_NODE_COLORS,
      ...(localColors === undefined ? {} : {
        ...currentNodeColors(localColors.current),
        forward: localColors.forward,
        backlink: localColors.backlink,
      }),
      highlight: highlightColor ?? DEFAULT_NODE_COLORS.highlight,
      normal: normalColor ?? DEFAULT_NODE_COLORS.normal,
      tag: tagColor ?? DEFAULT_NODE_COLORS.tag,
    };
    this.degreeSizing = normalizeDegreeSizingMode(degreeSizing);

    const previousNodes = new Map<NodeId, GraphNode>();
    for (const node of this.nodes) {
      previousNodes.set(node.id, node);
    }
    for (const node of newNodes) {
      preserveNodePosition(node, previousNodes.get(node.id));
      prepareNodeContent(node, enableImagePreview, `${window.location.origin}/`, getTr("Invalid note"));
    }
    previousNodes.clear();

    this.nodes = newNodes;
    prepareEdgeTitles(connections);
    this.links = connections;
    // Reindexing pays off only for dense graphs; keep the sparse refresh path unchanged.
    if (connections.length >= newNodes.length * MIN_LINKS_PER_NODE_FOR_INDEX_REUSE && newNodes.length > 0) {
      for (const node of newNodes) {
        previousNodes.set(node.id, node);
      }
      updateNodeDegreeSizing(this.nodes, this.links, this.degreeSizing, previousNodes);
      previousNodes.clear();
    } else {
      updateNodeDegreeSizing(this.nodes, this.links, this.degreeSizing);
    }
    releaseReplacedForces(this.simulation);
    this.simulation.nodes(this.nodes);
    this.applySimulationForces();
    this.simulation.alpha(1).alphaTarget(0).restart();
    this.rebuildDisplayObjects();
    // Anki installs pycmd asynchronously, after page scripts can already run.
    if (this.canvasHintPending && typeof pycmd === "function") {
      this.canvasHintPending = false;
      try {
        pycmd("AnkiNoteLinker-canvasRenderer");
      } catch (error) {
        console.warn("Could not show the Canvas performance hint.", error);
      }
    }
    this.needAdaptScale = adaptScale;
    this.simulation.tick(5);
    if (resetCenter) {
      this.centerOn(0, 0);
    }
  }

  focusNode(nodeId: NodeId): void {
    let attempts = 0;
    const focusWhenReady = (): void => {
      const node = this.nodes.find((candidate) => candidate.id === nodeId);
      if (node?.x !== undefined && node.y !== undefined) {
        this.centerOn(node.x, node.y);
        return;
      }
      attempts += 1;
      if (attempts < 20) {
        window.setTimeout(focusWhenReady, 100);
      }
    };
    focusWhenReady();
  }

  private applySimulationForces(): void {
    const links = this.links as D3Link[];
    this.simulation
      .force(
        "link",
        d3.forceLink<GraphNode, D3Link>(links)
          .id((node) => node.id)
          .distance((link) => isResolvedLink(link) ? linkDistance(link, this.degreeSizing) : 100),
      )
      .force("charge", d3.forceManyBody<GraphNode>().strength((node) => nodeChargeStrength(node, this.degreeSizing)))
      .force(
        "collide",
        this.degreeSizing === "none"
          ? null
          : d3.forceCollide<GraphNode>()
            .radius((node) => nodeCollisionRadius(node))
            .iterations(2)
            .strength(0.9),
      );
  }

  private initializePixi(): void {
    document.body.appendChild(this.app.canvas);
    if (ankiContext !== "GLOBAL_GRAPH") {
      const button = document.createElement("button");
      button.id = "local-graph-settings";
      button.type = "button";
      button.title = getTr("Local Graph Settings");
      button.setAttribute("aria-label", button.title);
      button.style.setProperty("--settings-icon", `url(${JSON.stringify(settingsIcon)})`);
      button.addEventListener("click", () => pycmd("AnkiNoteLinker-openLocalSettings"));
      document.body.appendChild(button);
    }
    this.app.canvas.addEventListener("mousedown", (event) => {
      if (event.button === 1) event.preventDefault();
    });
    this.app.canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    this.app.stage.x = window.innerWidth / 2;
    this.app.stage.y = window.innerHeight / 2;
    this.boundary.update();
    this.app.stage.eventMode = "static";
    this.rebuildDisplayObjects();

    window.addEventListener("resize", () => this.resize());
    this.app.stage.on("pointerdown", (event: FederatedPointerEvent) => {
      if (event.target !== this.app.stage || event.button === 1) {
        return;
      }
      this.stageDragGapX = this.app.stage.x - event.x;
      this.stageDragGapY = this.app.stage.y - event.y;
      this.pointerX = event.x;
      this.pointerY = event.y;
      this.draggingCanvas = true;
    });
    this.app.stage.on("pointerup", (event: FederatedPointerEvent) => this.finishPointerInteraction(event, true));
    this.app.stage.on("pointerupoutside", (event: FederatedPointerEvent) => {
      this.finishPointerInteraction(event, false);
    });
    this.app.stage.on("pointercancel", (event: FederatedPointerEvent) => {
      this.finishPointerInteraction(event, false);
    });
    this.app.stage.on("globalpointermove", (event: FederatedPointerEvent) => this.movePointer(event));
    this.app.stage.on("wheel", (event: FederatedWheelEvent) => this.zoomAnimation.start(event));
    this.app.ticker.add((ticker: Ticker) => this.tick(ticker));
  }

  private resize(): void {
    this.app.renderer.resize(window.innerWidth, window.innerHeight);
    if (
      this.lastWindowWidth !== null
      && this.lastWindowWidth !== 0
      && this.lastWindowHeight !== null
      && this.lastWindowHeight !== 0
    ) {
      this.app.stage.x *= window.innerWidth / this.lastWindowWidth;
      this.app.stage.y *= window.innerHeight / this.lastWindowHeight;
    }
    this.lastWindowWidth = window.innerWidth;
    this.lastWindowHeight = window.innerHeight;
    this.boundary.update();
  }

  private rebuildDisplayObjects(): void {
    document.body.style.cursor = "default";
    this.removeLabel();
    const handlers: NodeInteractionHandlers = {
      pointerDown: (node, circle, event) => this.startNodeGesture(node, circle, event),
      pointerEnter: (node) => this.showNodeLabel(node),
      pointerLeave: () => this.hideNodeLabel(),
    };
    this.scene.rebuild(this.nodes, this.links, this.nodeColors, handlers);
  }

  private startNodeGesture(node: GraphNode, circle: Graphics, event: FederatedPointerEvent): void {
    if (this.nodeGesture !== null) return;
    // Anki intercepts middle-button release on Linux, so never start a drag here.
    if (event.button === 1) {
      this.openNode(node, true);
      return;
    }
    if (event.button !== 0 && event.button !== 2) {
      return;
    }
    this.draggingCanvas = false;
    this.pointerX = event.x;
    this.pointerY = event.y;
    node.fx = circle.x;
    node.fy = circle.y;
    this.nodeGesture = {
      button: event.button,
      browse: event.button === 0 && browserModifier(event),
      dragGapX: circle.x - this.transform.toCanvasX(event.x),
      dragGapY: circle.y - this.transform.toCanvasY(event.y),
      dragging: false,
      node,
      pointerId: event.pointerId,
      startX: event.x,
      startY: event.y,
    };
  }

  private showNodeLabel(node: GraphNode): void {
    document.body.style.cursor = "pointer";
    this.removeLabel();
    this.label = createNodeLabel(node);
    document.body.appendChild(this.label);
    if (node.type !== "tag") renderGraphMath(this.label);
  }

  private hideNodeLabel(): void {
    document.body.style.cursor = "default";
    this.removeLabel();
  }

  private openNodeContextAction(node: GraphNode): void {
    if (node.type === "tag") {
      pycmd(`AnkiNoteLinker-tagSearch${String(node.id)}`);
    } else {
      pycmd(`AnkiNoteLinker-openNoteInNewEditor${String(node.id)}`);
    }
  }

  private openNode(node: GraphNode, browse: boolean): void {
    if (node.type === "tag") {
      pycmd(`AnkiNoteLinker-tagSearch${String(node.id)}`);
      return;
    }
    if (node.type === "me" && !browse) {
      return;
    }
    const command = browse || ankiContext === "BROWSER"
      ? "AnkiNoteLinker-openNoteInBrowser"
      : ankiContext === "EDIT_CURRENT"
        ? "AnkiNoteLinker-setNoteToEditor"
        : "AnkiNoteLinker-openNoteInPreviewer";
    pycmd(`${command}${String(node.id)}`);
  }

  private finishPointerInteraction(event: FederatedPointerEvent, activateNode: boolean): void {
    if (this.draggingCanvas) {
      this.draggingCanvas = false;
      this.boundary.update();
    }
    this.app.stage.interactiveChildren = true;
    const gesture = this.nodeGesture;
    if (gesture !== null && gesture.pointerId === event.pointerId) {
      this.releaseNodeGesture();
      if (activateNode && !gesture.dragging) {
        if (gesture.button === 2) {
          this.openNodeContextAction(gesture.node);
        } else {
          this.openNode(gesture.node, gesture.browse);
        }
      }
    }
  }

  private releaseNodeGesture(): void {
    const gesture = this.nodeGesture;
    if (gesture === null) return;
    this.nodeGesture = null;
    gesture.node.fx = null;
    gesture.node.fy = null;
    document.body.style.cursor = "default";
    this.simulation.alphaTarget(0).restart();
  }

  private movePointer(event: FederatedPointerEvent): void {
    this.pointerX = event.x;
    this.pointerY = event.y;
    const gesture = this.nodeGesture;
    if (gesture !== null && gesture.pointerId === event.pointerId) {
      if (!gesture.dragging) {
        const distance = Math.hypot(event.x - gesture.startX, event.y - gesture.startY);
        if (distance < NODE_DRAG_THRESHOLD) {
          if (this.label !== null) {
            positionLabel(this.label, event.x, event.y);
          }
          return;
        }
        gesture.dragging = true;
        document.body.style.cursor = "grabbing";
        this.removeLabel();
      }
      gesture.node.fx = this.transform.toCanvasX(event.x) + gesture.dragGapX;
      gesture.node.fy = this.transform.toCanvasY(event.y) + gesture.dragGapY;
      if (this.simulation.alphaTarget() < 0.5) {
        this.simulation.alphaTarget(0.5).restart();
      }
      this.draggingCanvas = false;
    } else if (this.draggingCanvas) {
      this.app.stage.interactiveChildren = false;
      this.app.stage.x = event.x + this.stageDragGapX;
      this.app.stage.y = event.y + this.stageDragGapY;
      this.boundary.update(false);
    }
    if (this.label !== null) {
      positionLabel(this.label, event.x, event.y);
    }
  }

  private applyZoomAt(scale: number, eventX: number, eventY: number): void {
    const gesture = this.nodeGesture;
    if (this.draggingCanvas || gesture !== null) {
      // Smooth zoom follows the current drag pointer, not an earlier wheel position.
      eventX = this.pointerX;
      eventY = this.pointerY;
    }
    const previousScale = this.app.stage.scale.x;
    const previousX = this.app.stage.x;
    const previousY = this.app.stage.y;
    const beforeX = this.transform.toCanvasX(eventX);
    const beforeY = this.transform.toCanvasY(eventY);
    this.app.stage.scale.set(scale);
    const afterX = this.transform.toCanvasX(eventX);
    const afterY = this.transform.toCanvasY(eventY);
    this.app.stage.x += this.transform.toClientLength(afterX - beforeX);
    this.app.stage.y += this.transform.toClientLength(afterY - beforeY);
    if (this.draggingCanvas) {
      this.stageDragGapX += this.app.stage.x - previousX;
      this.stageDragGapY += this.app.stage.y - previousY;
    }
    if (gesture !== null) {
      // Keep the grab offset constant in screen pixels as the canvas scale changes.
      gesture.dragGapX *= previousScale / scale;
      gesture.dragGapY *= previousScale / scale;
      gesture.node.x = gesture.node.fx = this.transform.toCanvasX(this.pointerX) + gesture.dragGapX;
      gesture.node.y = gesture.node.fy = this.transform.toCanvasY(this.pointerY) + gesture.dragGapY;
    }
    this.boundary.update();
  }

  private centerOn(canvasX: number, canvasY: number): void {
    const scale = this.app.stage.scale.x;
    this.centerAnimation.start(
      this.app.stage.x,
      this.app.stage.y,
      window.innerWidth / 2 - canvasX * scale,
      window.innerHeight / 2 - canvasY * scale,
    );
  }

  private tick(ticker: Ticker): void {
    this.adaptScale();
    this.centerAnimation.tick(ticker.deltaMS);
    this.zoomAnimation.tick(ticker.deltaMS);
    this.scene.layout(ticker.deltaMS);
  }

  private adaptScale(): void {
    if (!this.needAdaptScale) {
      return;
    }
    let left = 0;
    let right = 0;
    let top = 0;
    let bottom = 0;
    for (const node of this.nodes) {
      const x = coordinate(node.x);
      const y = coordinate(node.y);
      const radius = nodeRadius(node);
      left = Math.min(left, x - radius);
      right = Math.max(right, x + radius);
      top = Math.min(top, y - radius);
      bottom = Math.max(bottom, y + radius);
    }
    const scale = Math.min(
      this.zoomConfig.autoFitMaxScale,
      0.8 * window.innerWidth / (right - left + 80),
      0.8 * window.innerHeight / (bottom - top + 80),
    );
    this.app.stage.scale.set(Math.max(this.zoomConfig.minScale, Math.min(this.zoomConfig.maxScale, scale)));
    this.app.stage.x = window.innerWidth / 2;
    this.app.stage.y = window.innerHeight / 2;
    this.needAdaptScale = false;
    this.boundary.update();
  }

  private removeLabel(): void {
    this.label?.remove();
    this.label = null;
  }
}

const renderer = new PixiGraphRenderer();
const api: NewGraphBrowserApi = {
  focusNode: (nodeId) => renderer.focusNode(nodeId),
  reloadPage: (...args) => renderer.reloadPage(...args),
};
window.AnkiNoteLinkerNewGraph = api;
Object.assign(window, { reloadPage: (...args: Parameters<NewGraphBrowserApi["reloadPage"]>) => api.reloadPage(...args) });
