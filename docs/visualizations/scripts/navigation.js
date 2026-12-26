"use strict";

(() => {
  const { nodes, views } = ARCHITECTURE;
  const { icon, element } = Diagram;
  const get = id => document.getElementById(id);
  const menu = get("navigation");
  const inspector = get("inspector");
  const viewport = get("viewport");
  const board = get("board");
  const surface = get("surface");
  const theme = get("theme");

  function updateThemeLabel() {
    const light = document.documentElement.dataset.theme === "light";
    theme.title = light ? "Switch to dark mode" : "Switch to light mode";
    theme.setAttribute("aria-label", theme.title);
  }

  updateThemeLabel();
  theme.onclick = () => {
    const root = document.documentElement;
    root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
    updateThemeLabel();
    try {
      localStorage.setItem("investigation.architecture.theme", root.dataset.theme);
    } catch {
      // Keep the current selection for this page even when storage is blocked.
    }
  };

  const sections = [
    ["Architecture", ["overview", "Overview", "network"], ["platform", "Logical view", "map"]],
    ["Components", ["sources", "Source records", "file"], ["ingestion", "Ingestion", "import"],
      ["domain", "Domain processing", "layers"], ["storage", "Knowledge store", "database"],
      ["dataModel", "Data model", "fingerprint"], ["embedding", "Indexing", "vector"],
      ["retrieval", "Retrieval", "search"], ["generation", "Answer generation", "spark"],
      ["application", "Application", "chat"]],
    ["Perspectives", ["flow", "Investigation flow", "branch"], ["deployment", "Deployment", "server"],
      ["future", "Future plans", "history"]]
  ];

  for (const el of document.querySelectorAll("[data-icon]")) el.prepend(icon(el.dataset.icon));
  for (const [section, ...entries] of sections) {
    menu.append(element("h3", "", section));
    for (const [key, title, symbol] of entries) {
      const link = element("a", "", title);
      link.href = "#" + key;
      link.dataset.view = key;
      link.prepend(icon(symbol));
      menu.append(link);
    }
  }

  function toggleMenu(open) {
    menu.classList.toggle("open", open);
    get("menu").setAttribute("aria-expanded", open);
  }

  get("menu").onclick = () => toggleMenu(!menu.classList.contains("open"));
  document.addEventListener("click", event => {
    if (!get("menu").contains(event.target)) toggleMenu(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.classList.contains("open")) {
      toggleMenu(false);
      get("menu").focus();
    }
  });

  const fullscreen = get("fullscreen");
  fullscreen.hidden = !document.fullscreenEnabled;
  fullscreen.onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      get("hint").textContent = "Full screen is unavailable in this browser window.";
    }
  };
  document.addEventListener("fullscreenchange", () => {
    fullscreen.title = document.fullscreenElement ? "Exit full screen" : "Full screen";
    fullscreen.setAttribute("aria-label", fullscreen.title);
  });

  let dimensions;
  let zoom = 1;
  let autoFit = true;
  let trail = [];

  function setZoom(next, fit = false) {
    if (!dimensions || !viewport.clientWidth) return;
    const { width, height } = dimensions;
    const x = viewport.clientWidth / 2;
    const y = viewport.clientHeight / 2;
    const cx = (viewport.scrollLeft + x - board.offsetLeft) / zoom;
    const cy = (viewport.scrollTop + y - board.offsetTop) / zoom;
    autoFit = fit;
    zoom = fit ? Math.min(1.4, x * 2 / width, y * 2 / height)
      : Math.max(.25, Math.min(2.4, next));
    surface.style.width = Math.round(width * zoom) + "px";
    surface.style.height = Math.round(height * zoom) + "px";
    surface.style.minWidth = surface.style.minHeight = "100%";
    board.style.left = Math.max(0, (surface.clientWidth - width * zoom) / 2) + "px";
    board.style.top = Math.max(0, (surface.clientHeight - height * zoom) / 2) + "px";
    board.style.transform = "scale(" + zoom + ")";
    viewport.scrollLeft = fit ? 0 : cx * zoom + board.offsetLeft - x;
    viewport.scrollTop = fit ? 0 : cy * zoom + board.offsetTop - y;
    get("scale").textContent = Math.round(100 * zoom) + "%";
    get("out").disabled = zoom <= .25;
    get("in").disabled = zoom >= 2.4;
  }

  get("in").onclick = () => setZoom(zoom * 1.25);
  get("out").onclick = () => setZoom(zoom / 1.25);
  get("fit").onclick = () => setZoom(1, true);
  new ResizeObserver(() => setZoom(zoom, autoFit)).observe(viewport);

  let drag;
  viewport.addEventListener("pointerdown", event => {
    if (event.pointerType !== "mouse" || event.button || event.target.closest("button")) return;
    drag = { x: event.clientX + viewport.scrollLeft, y: event.clientY + viewport.scrollTop };
    viewport.setPointerCapture(event.pointerId);
    viewport.classList.add("dragging");
  });
  viewport.addEventListener("pointermove", event => {
    if (!drag) return;
    viewport.scrollLeft = drag.x - event.clientX;
    viewport.scrollTop = drag.y - event.clientY;
  });
  viewport.addEventListener("lostpointercapture", () => {
    drag = null;
    viewport.classList.remove("dragging");
  });

  function toggleList(show) {
    get("connections").hidden = !show;
    get("diagram").hidden = show;
    get("outline").textContent = show ? "View diagram" : "View as list";
    get("outline").setAttribute("aria-expanded", show);
    if (!show) setZoom(1, true);
  }
  get("outline").onclick = () => toggleList(get("connections").hidden);

  function inspect(view, id) {
    const data = nodes[id];
    get("component-name").textContent = data.title;
    get("component-status").textContent = Diagram.status(view, id) + " · " + view.title;
    get("component-icon").replaceChildren(icon(data.icon));
    get("detail").textContent = data.detail;
    get("implementation").hidden = !data.source;
    get("implementation").querySelector("h3").textContent = data.source.startsWith("docs/")
      ? "Design reference" : "Repository path";
    get("source").textContent = data.source;
    get("source").href = "../../" + data.source;
    const related = get("related");
    related.replaceChildren();
    for (const [from, to, label] of view.edges) {
      if (from !== id && to !== id) continue;
      if (!related.childElementCount) related.append(element("h3", "", "Connections"));
      related.append(element("p", "", nodes[from].title + " → " + nodes[to].title + " · " + label));
    }
    inspector.showModal();
  }
  inspector.addEventListener("click", event => {
    if (event.target !== inspector) return;
    const rect = inspector.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) inspector.close();
  });

  function select(id) {
    const view = views[trail.at(-1)];
    const next = Diagram.target(view, id);
    if (!next) return inspect(view, id);
    const seen = trail.indexOf(next);
    location.hash = (seen < 0 ? [...trail, next] : trail.slice(0, seen + 1)).join("/");
  }

  function render() {
    // Store the actual drill-down path in the URL so Back and shared links work.
    const keys = location.hash.slice(1).split("/");
    trail = [];
    for (const key of keys) {
      if (!Object.hasOwn(views, key) || trail.includes(key)) break;
      const parent = views[trail.at(-1)];
      if (parent && !Object.keys(parent.positions).some(id => nodes[id].target === key)) break;
      trail.push(key);
    }
    if (!trail.length) trail = ["overview"];
    const key = trail.at(-1);
    const view = views[key];
    if (inspector.open) inspector.close();
    for (const link of menu.querySelectorAll("a")) {
      if (link.dataset.view === key) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    const crumbs = get("breadcrumbs");
    const root = element("a", "", "Architecture");
    root.href = "#overview";
    crumbs.replaceChildren(root);
    trail.forEach((part, index) => {
      const span = element("span");
      const title = part === "overview" ? "Overview" : views[part].title;
      if (index === trail.length - 1) span.append(title);
      else {
        const link = element("a", "", title);
        link.href = "#" + trail.slice(0, index + 1).join("/");
        span.append(link);
      }
      crumbs.append(span);
    });
    document.title = view.title + " · " + nodes.system.title;
    get("title").textContent = view.title;
    get("summary").textContent = view.summary;
    get("hint").textContent = view.note || "Select a component to explore its structure or inspect its role.";
    dimensions = Diagram.draw(view, select);
    setZoom(1, true);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      board.animate([{ opacity: .3, translate: "0 5px" }, { opacity: 1, translate: "0 0" }], { duration: 190 });
    }
    get("title").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  window.addEventListener("hashchange", render);
  matchMedia("(max-width: 700px)").addEventListener("change", render);
  render();
})();
