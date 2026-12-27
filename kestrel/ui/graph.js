// The knowledge graph of one client. A click on a box marks everything that leads to it and follows from it.
// The drawing comes from graph.py, where every name from the data is escaped.

const HINT = "Click a box to follow its links. Red lines cost points or lower the health. A dashed box was found by AI.";

export default function ({ data, parentElement }) {
  const words = parentElement.querySelector(".words");
  const graph = parentElement.querySelector(".graph");
  const stop = new AbortController();
  graph.innerHTML = data.drawing;
  const drawing = graph.firstElementChild;
  const boxes = [...drawing.querySelectorAll("[data-box]")];
  const lines = [...drawing.querySelectorAll("[data-from]")];

  // All lines that can be reached from a box, in one direction only.
  const follow = (name, near, far) => {
    const found = new Set();
    const open = [name];
    while (open.length) {
      const here = open.pop();
      lines
        .filter((line) => line.dataset[near] === here && !found.has(line))
        .forEach((line) => {
          found.add(line);
          open.push(line.dataset[far]);
        });
    }
    return found;
  };

  const choose = (box) => {
    const name = box?.dataset.box;
    const linked = box ? new Set([...follow(name, "from", "to"), ...follow(name, "to", "from")]) : new Set();
    const names = new Set([name, ...[...linked].flatMap((line) => [line.dataset.from, line.dataset.to])]);
    drawing.classList.toggle("following", Boolean(box));
    lines.forEach((line) => line.classList.toggle("linked", linked.has(line)));
    boxes.forEach((one) => {
      one.classList.toggle("linked", names.has(one.dataset.box));
      one.classList.toggle("chosen", one === box);
      one.setAttribute("aria-pressed", one === box);
    });
    words.textContent = box ? box.dataset.words : HINT;
  };

  const listen = (target, event, action) => target.addEventListener(event, action, { signal: stop.signal });
  boxes.forEach((box) => {
    const toggle = () => choose(box.classList.contains("chosen") ? null : box);
    box.setAttribute("role", "button");
    box.setAttribute("tabindex", "0");
    box.setAttribute("aria-label", box.dataset.words);
    listen(box, "click", toggle);
    listen(box, "keydown", (event) => {
      if (event.key === "Escape") choose(null);
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      toggle();
    });
  });
  choose(null);
  return () => stop.abort();
}
