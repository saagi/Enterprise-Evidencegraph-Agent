"use strict";

const Diagram = (() => {
  const { nodes, views } = ARCHITECTURE;
  const icons = [
    "network", "layers", "ticket", "branch", "database", "users", "cloud", "file",
    "import", "fingerprint", "history", "chip", "vector", "chat", "server", "search",
    "check", "spark", "map", "expand", "fit", "menu", "arrow", "info"
  ];
  const board = document.getElementById("board");
  const portrait = matchMedia("(max-width: 700px)");
  const halfWidth = 118;
  const halfHeight = 66;

  function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  function icon(name) {
    const item = element("span", "icon");
    item.setAttribute("aria-hidden", "true");
    item.style.setProperty("--offset", (100 * icons.indexOf(name) / (icons.length - 1)) + "%");
    return item;
  }

  function svg(parent, tag, attributes, text) {
    const item = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) item.setAttribute(name, value);
    if (text) item.textContent = text;
    parent.append(item);
    return item;
  }

  function markers(layer) {
    const defs = svg(layer, "defs", {});
    for (const [style, color] of Object.entries({
      normal: "var(--connector)", return: "var(--teal)", optional: "var(--amber)", planned: "var(--amber)"
    })) {
      const marker = svg(defs, "marker", {
        id: "tip-" + style, orient: "auto", markerWidth: 9, markerHeight: 9, refX: 8, refY: 4
      });
      svg(marker, "path", { d: "M0 0 L8 4 L0 8 L2 4Z", fill: color });
    }
  }

  function boundary(layer, [title, ...ids], positions) {
    const xs = ids.map(id => positions[id].x);
    const ys = ids.map(id => positions[id].y);
    const x = Math.min(...xs) - halfWidth - 18;
    const y = Math.min(...ys) - halfHeight - 40;
    svg(layer, "rect", {
      x, y, width: Math.max(...xs) + halfWidth + 18 - x,
      height: Math.max(...ys) + halfHeight + 18 - y, rx: 15, class: "boundary"
    });
    // Leave space above the first node when the group has an incoming vertical link.
    const inset = Math.min(...ys) > 230 && Math.max(...xs) > Math.min(...xs) ? 155 : 17;
    svg(layer, "text", { x: x + inset, y: y + 25, class: "group-label" }, title.toUpperCase());
  }

  // The same routing rules apply to every view. Hints separate request/response
  // pairs and route long return paths around the outside of a group.
  function route(a, b, hint, rotated) {
    const side = rotated ? halfHeight : halfWidth;
    const endCap = rotated ? halfWidth : halfHeight;
    const dx = Math.sign(b.x - a.x);
    const dy = Math.sign(b.y - a.y);
    const midX = (a.x + b.x) / 2;
    const midY = (a.y + b.y) / 2;
    const shift = hint === "upper" ? -32 : hint === "lower" ? 32 : 0;
    if (hint === "below") {
      const y = a.y + endCap + 52;
      return [`M${a.x} ${a.y + endCap} V${y} H${b.x} V${b.y + endCap + 3}`, midX, y - 9];
    }
    if (hint === "between") {
      const start = a.x + dx * side * .48;
      const end = b.x - dx * side * .48;
      const y = midY - 9;
      return [`M${start} ${a.y + endCap} V${y} H${end} V${b.y - endCap - 3}`, midX, y - 8];
    }
    if (!dx) {
      const offset = hint === "left" ? -42 : hint === "right" ? 42 : 0;
      const x = a.x + offset;
      const labelX = x + (offset === 0 ? 0 : Math.sign(offset) * 33);
      return [`M${x} ${a.y + dy * endCap} V${b.y - dy * (endCap + 3)}`, rotated ? x - 10 : labelX, midY + 5];
    }
    const start = a.x + dx * side;
    const end = b.x - dx * (side + 3);
    const y1 = a.y + (shift || dy * 34);
    const y2 = b.y + (shift || -dy * 34);
    if (!dy) return [`M${start} ${y1} H${end}`, midX + (rotated ? shift * .48 + 5 : 0),
      rotated ? y1 + shift : y1 - 10];
    const bend = midX + shift * dx;
    return [`M${start} ${y1} H${bend} V${y2} H${end}`, rotated ? bend - 10 : midX,
      rotated ? midY : y2 - 10];
  }

  function status(view, id) {
    if (view.planned) return id === "retrieval" ? "current" : "planned";
    if (view === views.dataModel) return "current";
    return nodes[id].status || "current";
  }

  function target(view, id) {
    const child = nodes[id].target;
    return child && views[child] !== view ? child : "";
  }

  function nodeButton(view, id, point, select) {
    const data = nodes[id];
    const child = target(view, id);
    const button = element("button", "node");
    button.dataset.id = id;
    button.dataset.type = data.icon;
    button.dataset.status = status(view, id);
    Object.assign(button.style, {
      left: point.x - halfWidth + "px", top: point.y - halfHeight + "px",
      width: 2 * halfWidth + "px", height: 2 * halfHeight + "px"
    });
    const symbol = element("span", "symbol");
    symbol.append(icon(data.icon));
    const types = { jira: "Source", github: "Source", system: "Platform", provider: "External AI", team: "Users" };
    const kind = button.dataset.status === "current"
      ? (types[id] || (view.planned ? "Current" : child ? "Explore" : "Details"))
      : button.dataset.status;
    button.append(symbol, element("span", "kind", kind), icon(child ? "arrow" : "info"),
      element("strong", "", data.title), element("small", "", data.caption));
    button.title = child ? "Open " + views[child].title : "View details";
    button.onclick = () => select(id);
    return button;
  }

  function legend(view) {
    const key = document.getElementById("legend");
    key.replaceChildren();
    for (const [name, text] of [["arrow", "Explore"], ["info", "Details"]]) {
      const item = element("span", "", text);
      item.prepend(icon(name));
      key.append(item);
    }
    if (view.planned) key.append(element("span", "line optional", "Proposed"));
    else key.append(element("span", "line", "Data flow"));
    if (view.edges.some(edge => edge[3] === "optional")) key.append(element("span", "line optional", "Optional"));
    if (view.edges.some(edge => edge[3] === "return")) key.append(element("span", "line return", "Response"));
  }

  function draw(view, select) {
    // Transpose the flow for phones. Only the connector paths rotate, so all
    // text and controls stay upright and keyboard order stays the same.
    const rotated = portrait.matches;
    const positions = {};
    const layout = {};
    const swap = ({ x, y }) => ({ x: y, y: x });
    const rows = Math.max(...Object.values(view.positions).map(pair => pair[1]));
    for (const [id, [column, row]] of Object.entries(view.positions)) {
      layout[id] = rotated
        ? { x: 121 + column * 254, y: 144 + Math.floor(row * 2) / 2 * 400 }
        : { x: 154 + column * 396, y: 124 + row * (rows === 2 ? 212 : 236) };
      positions[id] = rotated ? swap(layout[id]) : layout[id];
    }
    const loop = view.edges.some(edge => edge[4] === "below");
    const width = rotated ? Math.max(...Object.values(positions).map(p => p.x)) + (loop ? 194 : 144) : 1100;
    const lastRow = Math.max(...Object.values(positions).map(point => point.y));
    const height = lastRow + (loop && !rotated ? 145 : 108);
    board.replaceChildren();
    board.style.width = width + "px";
    board.style.height = height + "px";
    const layer = svg(board, "svg", { width, height, "aria-hidden": true });
    markers(layer);
    for (const group of view.groups || []) boundary(layer, group, positions);
    const lines = svg(layer, "g", { transform: rotated ? "matrix(0 1 1 0 0 0)" : "" });
    const labels = [];
    for (const [from, to, label, style, hint] of view.edges) {
      const type = style || (view.planned ? "planned" : "normal");
      const [d, x, y] = route(layout[from], layout[to], hint, rotated);
      svg(lines, "path", { d, class: "edge " + type, "marker-end": "url(#tip-" + type + ")" });
      const vertical = rotated && hint === "below";
      const text = rotated && label === "Question + evidence" ? "AI request" : label;
      labels.push([rotated ? y : x, rotated ? x : y, text, type, vertical]);
    }
    for (const [x, y, label, type, vertical] of labels) {
      svg(layer, "text", { x, y, class: "edge-label " + type,
        transform: vertical ? `rotate(-90 ${x} ${y})` : "" }, label);
    }
    const list = document.getElementById("connections");
    list.replaceChildren();
    for (const [id, point] of Object.entries(positions)) {
      board.append(nodeButton(view, id, point, select));
      const item = element("article");
      const button = element("button", "", nodes[id].title);
      button.append(icon(target(view, id) ? "arrow" : "info"));
      button.onclick = () => select(id);
      item.append(button, element("p", "", nodes[id].caption));
      for (const [from, to, label, style] of view.edges) {
        if (id !== from) continue;
        const suffix = style === "optional" ? " (optional)" : "";
        item.append(element("p", "", label + " → " + nodes[to].title + suffix));
      }
      list.append(item);
    }
    legend(view);
    return { width, height };
  }

  return { draw, element, icon, status, target };
})();
