// A flow chart whose steps can be clicked. A click opens the card of the step at the side of the window.
// The drawing and the words are fixed text of our own, so they may go into the page as they are.

const GAP = 12; // between the chart and the card
const ON_A_PHONE = window.matchMedia("(max-width: 700px)"); // the same width as in chart.css
const NO_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");

export default function ({ data, parentElement }) {
  const find = (name) => parentElement.querySelector(name);
  const chart = find(".chart");
  const card = find(".card");
  const stop = new AbortController();
  const listen = (target, event, action) => target.addEventListener(event, action, { signal: stop.signal });

  if (card.matches(":popover-open")) card.hidePopover(); // left open by an earlier run of the page
  chart.innerHTML = data.drawing;
  const drawing = chart.firstElementChild;
  drawing.setAttribute("role", "group");
  drawing.setAttribute("aria-label", data.description);
  const shapes = [...drawing.querySelectorAll("[data-step]")];
  let current = -1; // the place of the open card, or -1

  const fill = (name, text) => {
    find(name).textContent = text;
    find(name).hidden = !text;
  };
  const list = (name, lines) =>
    find(name).replaceChildren(
      ...lines.map((line) => Object.assign(document.createElement("li"), { textContent: line })),
    );

  // The chart gets narrower while a card is open, so that the card covers no step.
  const makeRoom = () => {
    const room = document.documentElement.clientWidth - card.offsetWidth - GAP - chart.getBoundingClientRect().left;
    chart.style.maxWidth = current < 0 || ON_A_PHONE.matches ? "" : `${room}px`;
  };

  const bringIntoView = (shape) => {
    const behavior = NO_MOTION.matches ? "auto" : "smooth";
    const frame = chart.getBoundingClientRect();
    const box = shape.getBoundingClientRect();
    if (!ON_A_PHONE.matches && frame.height < window.innerHeight * 0.85) {
      chart.scrollBy({ left: box.left + box.width / 2 - frame.left - frame.width / 2, behavior });
      chart.scrollIntoView({ block: "nearest", behavior });
    } else {
      shape.scrollIntoView({ block: "center", inline: "center", behavior });
    }
  };

  const show = (place, clicked) => {
    const { cards } = data;
    const one = cards[place];
    current = place;
    fill(".place", `Step ${place + 1} of ${cards.length}`);
    fill(".kind", one.kind_name);
    card.dataset.kind = one.kind;
    fill("h3", one.title);
    fill(".what", one.what);
    list(".happens", one.happens);
    list(".needs", one.needs);
    fill(".demo", one.demo);
    fill(".module", one.module && `In the code: ${one.module}`);
    find(".words").scrollTop = 0;
    find(".go-back").disabled = place === 0;
    find(".go-on").disabled = place === cards.length - 1;
    fill(".go-on span", cards[place + 1]?.title ?? "");

    const chosen = shapes.filter((shape) => shape.dataset.step === one.step);
    shapes.forEach((shape) => {
      shape.classList.toggle("chosen", chosen.includes(shape));
      shape.setAttribute("aria-expanded", chosen.includes(shape));
    });
    drawing.classList.add("reading");
    if (!card.matches(":popover-open")) {
      document.dispatchEvent(new CustomEvent("kestrel-card", { detail: card }));
      card.showPopover();
    }
    makeRoom();
    bringIntoView(clicked ?? chosen[0]);
    if (clicked || !card.contains(card.getRootNode().activeElement) || card.querySelector(":focus:disabled")) {
      card.focus({ preventScroll: true });
    }
  };

  const close = () => {
    if (current < 0) return;
    const last = drawing.querySelector(".chosen");
    current = -1;
    card.hidePopover();
    drawing.classList.remove("reading");
    shapes.forEach((shape) => {
      shape.classList.remove("chosen");
      shape.setAttribute("aria-expanded", false);
    });
    makeRoom();
    last.focus({ preventScroll: true });
  };

  const move = (by) => {
    if (data.cards[current + by]) show(current + by);
  };

  shapes.forEach((shape) => {
    const open = () => show(data.cards.findIndex((one) => one.step === shape.dataset.step), shape);
    shape.setAttribute("role", "button");
    shape.setAttribute("tabindex", "0");
    shape.setAttribute("aria-expanded", false);
    listen(shape, "click", open);
    listen(shape, "keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      open();
    });
  });
  listen(find(".begin"), "click", () => show(0));
  listen(find(".go-back"), "click", () => move(-1));
  listen(find(".go-on"), "click", () => move(1));
  listen(find(".shut"), "click", close);
  listen(window, "resize", makeRoom);
  listen(document, "kestrel-card", (event) => event.detail !== card && close()); // only one card at a time
  listen(document, "keydown", (event) => {
    if (current < 0 || event.ctrlKey || event.altKey || event.metaKey) return;
    const action = { Escape: close, ArrowLeft: () => move(-1), ArrowRight: () => move(1) }[event.key];
    if (!action) return;
    event.preventDefault(); // an arrow key would also move the chart sideways
    action();
  });

  return () => stop.abort();
}
