// A flow chart whose steps can be clicked. A click opens the card of the step at the side of the window.
// A story goes through the chart by itself: a label moves along the arrows, and the card says what happened.
// The drawing is a file of our own, so it may go into the page as it is. All words go in as text only.

const GAP = 12; // between the chart and the card
const ON_A_PHONE = window.matchMedia("(max-width: 700px)"); // the same width as in chart.css
const NO_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");
const SVG = "http://www.w3.org/2000/svg";
const NEAR = 14; // so far from a box an arrow may start or end
const MARKS = /(\[[^\]]+\])/; // a place where words were taken out
const REFUSING = ["drop_sign", "drop_sentence"]; // what stands on these cards is crossed out
const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
const ICONS = {
  Play: "M7 4l13 8-13 8z",
  Pause: "M6 4h4v16H6zM14 4h4v16h-4z",
  "Play again": "M12 5V1L7 6l5 5V7a6 6 0 1 1-6 6H4a8 8 0 1 0 8-8z",
};
const played = new Set(); // runs that already went through the chart by themselves
let speed = 1; // stays when the page runs again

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
  let told = null; // the open story: what goes through, where it is, and if it goes on by itself
  let timer = 0;
  let ready = 0; // the moment at which the timer goes off
  let land = null; // ends the flight of the labels at once
  let isHeld = false; // the labels stand still on their way
  let arrows = []; // which arrow goes from which step to which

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

  const placeOf = (step) => data.cards.findIndex((one) => one.step === step);
  const shapesOf = (step) => shapes.filter((shape) => shape.dataset.step === step);

  // The card of a step, with what happened there if a story is open.
  const open = (place, clicked) => {
    const one = data.cards[place];
    const stop = told?.story.stops[told.at];
    current = place;
    fill(".kind", one.kind_name);
    card.dataset.kind = one.kind;
    card.dataset.refused = Boolean(stop) && REFUSING.includes(one.step);
    fill("h3", one.title);
    find(".about-step").hidden = Boolean(stop);
    find(".happened").hidden = !stop;
    if (stop) tell(stop);
    else explain(one);
    find(".words").scrollTop = 0;

    const chosen = shapesOf(one.step);
    const passed = told ? told.story.stops.slice(0, told.at).map(({ step }) => step) : [];
    shapes.forEach((shape) => {
      shape.classList.toggle("chosen", chosen.includes(shape));
      shape.classList.toggle("passed", passed.includes(shape.dataset.step));
      shape.setAttribute("aria-expanded", chosen.includes(shape));
    });
    drawing.classList.add("reading");
    if (!card.matches(":popover-open")) {
      document.dispatchEvent(new CustomEvent("kestrel-card", { detail: card }));
      card.showPopover();
    }
    makeRoom();
    if (clicked || !told) bringIntoView(clicked ?? chosen[0]);
    // A story that goes on by itself must not take the focus from another part of the page.
    const isOutside = !card.contains(card.getRootNode().activeElement) && !told?.at;
    if (clicked || isOutside || card.querySelector(":focus:disabled")) {
      card.focus({ preventScroll: true });
    }
  };

  const explain = (one) => {
    const { cards } = data;
    const place = cards.indexOf(one);
    fill(".place", `Step ${place + 1} of ${cards.length}`);
    fill(".what", one.what);
    list(".happens", one.happens);
    list(".needs", one.needs);
    fill(".demo", one.demo);
    fill(".module", one.module && `In the code: ${one.module}`);
    find(".go-back").disabled = place === 0;
    find(".go-on").disabled = place === cards.length - 1;
    find(".player").hidden = true;
    fill(".go-on span", cards[place + 1]?.title ?? "");
  };

  const tell = (stop) => {
    const { story, at } = told;
    const next = story.stops[at + 1];
    fill(".place", `${story.title}: ${at + 1} of ${story.stops.length}`);
    fill(".said", stop.said);
    find(".shown").replaceChildren(
      ...stop.shown.flatMap(([name, words]) => {
        const text = document.createElement("dd");
        text.append(
          ...words.split(MARKS).map((part, number) => {
            const piece = document.createElement(number % 2 ? "mark" : "span");
            piece.textContent = part;
            return piece;
          }),
        );
        return [Object.assign(document.createElement("dt"), { textContent: name }), text];
      }),
    );
    find(".go-back").disabled = at === 0;
    find(".go-on").disabled = !next;
    fill(".go-on span", next ? data.cards[placeOf(next.step)].title : "");
    find(".player").hidden = NO_MOTION.matches;
    sayPlay();
    saySpeed();
  };

  const isAtTheEnd = () => told.at === told.story.stops.length - 1;

  const sayPlay = () => {
    const name = told.goesOn ? "Pause" : isAtTheEnd() ? "Play again" : "Play";
    find(".play").setAttribute("aria-label", name);
    find(".play").title = `${name} (space bar)`;
    find(".play path").setAttribute("d", ICONS[name]);
  };

  const saySpeed = () =>
    speeds.forEach((button, number) => button.setAttribute("aria-pressed", SPEEDS[number] === speed));

  // --- A story on its way through the chart ---

  // The arrows say themselves which steps they join: their ends lie at the boxes.
  const readArrows = () => {
    const boxes = shapes.map((shape) => [shape.dataset.step, shape.getBBox()]);
    const at = ({ x, y }) =>
      boxes.find(
        ([step, box]) =>
          step !== "mvp" &&
          x > box.x - NEAR &&
          x < box.x + box.width + NEAR &&
          y > box.y - NEAR &&
          y < box.y + box.height + NEAR,
      )?.[0];
    arrows = [...drawing.querySelectorAll("path[class]")]
      .filter((path) => !path.closest("defs, [data-step]"))
      .map((path) => ({
        path,
        from: at(path.getPointAtLength(0)),
        to: at(path.getPointAtLength(path.getTotalLength())),
      }))
      .filter(({ from, to }) => from && to && from !== to);
  };

  // The shortest way along the arrows from one step to another.
  const wayBetween = (from, to) => {
    const ways = [[from, []]];
    const seen = new Set([from]);
    for (const [here, way] of ways) {
      if (here === to) return way;
      arrows
        .filter((arrow) => arrow.from === here && !seen.has(arrow.to))
        .forEach((arrow) => {
          seen.add(arrow.to);
          ways.push([arrow.to, [...way, arrow.path]]);
        });
    }
    return [];
  };

  // What travels into a step: from each earlier step with an arrow to it. Else only from the last one.
  const travelsInto = (at) => {
    const { stops } = told.story;
    const { step } = stops[at];
    const last = stops.findLastIndex((stop, number) => number < at && stop.step === step);
    const direct = stops
      .slice(last + 1, at)
      .flatMap((stop) =>
        arrows
          .filter((arrow) => arrow.from === stop.step && arrow.to === step)
          .map((arrow) => ({ label: stop.carries, way: [arrow.path] })),
      );
    if (direct.length || at === 0) return direct;
    return [{ label: stops[at - 1].carries, way: wayBetween(stops[at - 1].step, step) }].filter(
      ({ way }) => way.length,
    );
  };

  const drawLabel = (words) => {
    const group = document.createElementNS(SVG, "g");
    group.setAttribute("class", "travels");
    const dot = group.appendChild(document.createElementNS(SVG, "circle"));
    dot.setAttribute("r", 7);
    drawing.append(group);
    if (!words) return group;
    const plate = group.appendChild(document.createElementNS(SVG, "rect"));
    const text = group.appendChild(document.createElementNS(SVG, "text"));
    text.textContent = words;
    text.setAttribute("text-anchor", "middle");
    text.setAttribute("y", -17);
    const width = text.getComputedTextLength() + 18;
    Object.entries({ x: -width / 2, y: -32, width, height: 22, rx: 4 }).forEach(([name, value]) =>
      plate.setAttribute(name, value),
    );
    return group;
  };

  // Moves the labels, then calls `arrived`. `land` ends it at once.
  const fly = (travellers, arrived) => {
    const flights = travellers.map(({ label, way }) => ({
      label: drawLabel(label),
      way: way.map((path) => [path, path.getTotalLength()]),
    }));
    const longest = Math.max(...flights.map(({ way }) => way.reduce((sum, [, length]) => sum + length, 0)));
    const time = Math.min(2200, 550 + longest * 2.2);
    let gone = 0;
    let last = 0;
    let frame = 0;
    isHeld = false;
    const move = (now) => {
      if (last && !isHeld) gone += (now - last) * speed;
      last = now;
      const share = Math.min(1, gone / time);
      const eased = share < 0.5 ? 2 * share * share : 1 - (2 - 2 * share) ** 2 / 2;
      flights.forEach(({ label, way }) => {
        let left = eased * way.reduce((sum, [, length]) => sum + length, 0);
        const [path] = way.find(([, length]) => left <= length || void (left -= length)) ?? way.at(-1);
        const { x, y } = path.getPointAtLength(left);
        label.setAttribute("transform", `translate(${x} ${y})`);
      });
      if (share < 1) frame = requestAnimationFrame(move);
      else land();
    };
    land = (isAborted) => {
      cancelAnimationFrame(frame);
      flights.forEach(({ label }) => label.remove());
      land = null;
      if (isAborted !== true) arrived();
    };
    frame = requestAnimationFrame(move);
  };

  const pause = () => {
    clearTimeout(timer);
    if (!told) return;
    told.goesOn = false;
    sayPlay();
  };

  const wait = () => {
    clearTimeout(timer);
    if (!told?.goesOn) return;
    if (isAtTheEnd()) {
      pause();
      return;
    }
    const { said, shown } = told.story.stops[told.at];
    const letters = said.length + shown.flat().join("").length;
    goOnAfter(Math.min(7500, 1100 + 27 * letters) / speed);
  };

  const goOnAfter = (time) => {
    clearTimeout(timer);
    ready = performance.now() + time;
    timer = setTimeout(() => goTo(told.at + 1), time);
  };

  // Counts from now on, also for a label on its way and for a card that is open already.
  const setSpeed = (wanted) => {
    const left = Math.max(0, ready - performance.now()) * (speed / wanted);
    speed = wanted;
    saySpeed();
    if (told?.goesOn && !land) goOnAfter(left);
  };

  const goTo = (at) => {
    clearTimeout(timer);
    land?.(true);
    const { step } = told.story.stops[at];
    const isForward = at === told.at + 1;
    const arrive = () => {
      told.at = at;
      open(placeOf(step));
      wait();
    };
    const travellers = isForward && !NO_MOTION.matches ? travelsInto(at) : [];
    bringIntoView(shapesOf(step)[0]);
    if (travellers.length) fly(travellers, arrive);
    else arrive();
  };

  const begin = (story, goesOn = !NO_MOTION.matches) => {
    leave();
    readArrows();
    told = { story, at: -1, goesOn };
    buttons.forEach((button) => button.setAttribute("aria-pressed", button.dataset.key === story.key));
    goTo(0);
  };

  // Ends the story. The card may stay open.
  const leave = () => {
    clearTimeout(timer);
    land?.(true);
    told = null;
    buttons.forEach((button) => button.setAttribute("aria-pressed", false));
  };

  const show = (place, clicked) => {
    leave();
    open(place, clicked);
  };

  const close = () => {
    if (current < 0) return;
    leave();
    const last = drawing.querySelector(".chosen");
    current = -1;
    card.hidePopover();
    drawing.classList.remove("reading");
    shapes.forEach((shape) => {
      shape.classList.remove("chosen", "passed");
      shape.setAttribute("aria-expanded", false);
    });
    makeRoom();
    last?.focus({ preventScroll: true });
  };

  const move = (by) => {
    if (!told) {
      if (data.cards[current + by]) show(current + by);
      return;
    }
    pause(); // whoever clicks reads at their own speed
    if (land && by > 0) land();
    else if (told.story.stops[told.at + by]) goTo(told.at + by);
  };

  const playOrPause = () => {
    if (told.goesOn) {
      pause();
      isHeld = Boolean(land);
      return;
    }
    told.goesOn = true;
    isHeld = false;
    if (land) sayPlay(); // the label goes on from where it stands
    else if (isAtTheEnd()) begin(told.story, true);
    else {
      sayPlay();
      goTo(told.at + 1);
    }
  };

  shapes.forEach((shape) => {
    const read = () => show(placeOf(shape.dataset.step), shape);
    shape.setAttribute("role", "button");
    shape.setAttribute("tabindex", "0");
    shape.setAttribute("aria-expanded", false);
    listen(shape, "click", read);
    listen(shape, "keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      read();
    });
  });
  // The buttons of the stories, in the order in which they come.
  const buttons = data.stories.map((story) => {
    const button = Object.assign(document.createElement("button"), { type: "button", title: story.about });
    button.dataset.key = story.key;
    button.setAttribute("aria-pressed", false);
    ["strong", "span"].forEach((kind, number) =>
      button
        .appendChild(document.createElement(kind))
        .append(document.createTextNode([story.title, story.criterion][number])),
    );
    listen(button, "click", () => begin(story));
    return button;
  });
  find(".examples").hidden = !buttons.length;
  find(".stories").replaceChildren(...buttons);

  const speeds = SPEEDS.map((one) => {
    const button = Object.assign(document.createElement("button"), { type: "button", textContent: `${one}x` });
    listen(button, "click", () => setSpeed(one));
    return button;
  });
  find(".speeds").replaceChildren(...speeds);

  listen(find(".play"), "click", playOrPause);
  listen(find(".begin"), "click", () => show(0));
  listen(find(".go-back"), "click", () => move(-1));
  listen(find(".go-on"), "click", () => move(1));
  listen(find(".shut"), "click", close);
  listen(window, "resize", makeRoom);
  listen(document, "kestrel-card", (event) => event.detail !== card && close()); // only one card at a time
  listen(document, "keydown", (event) => {
    if (current < 0 || event.ctrlKey || event.altKey || event.metaKey) return;
    const isIn = (what) => event.composedPath()[0].closest?.(what);
    if (isIn("input, textarea, [role=combobox], [role=tab]")) return; // it needs these keys itself
    const keys = { Escape: close, ArrowLeft: () => move(-1), ArrowRight: () => move(1) };
    if (told && !NO_MOTION.matches && !isIn("button, a, [role=button]")) keys[" "] = playOrPause;
    const action = keys[event.key];
    if (!action) return;
    event.preventDefault(); // these keys would also move the page or the chart
    action();
  });

  // On a tab that is not open the chart has no size. A card must not stay open there.
  const size = new ResizeObserver(() => chart.offsetWidth || close());
  size.observe(chart);

  const { key, run } = data.play ?? {};
  const first = data.stories.find((story) => story.key === key);
  if (first && !(run && played.has(run))) {
    if (run) played.add(run);
    begin(first);
  }

  return () => {
    leave();
    size.disconnect();
    stop.abort();
  };
}
