{
  document.querySelector(".install-copy").addEventListener("click", async ({ currentTarget: button }) => {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Copy failed";
    }
    setTimeout(() => (button.textContent = "Copy"), 1500);
  });

  // The stage plays a recording: which line ran, what the player said, and what the server received.
  // The picture is drawn from those numbers.

  const stage = document.querySelector(".stage");
  const scenes = JSON.parse(stage.querySelector(".demo-data").textContent);
  const find = (name) => stage.querySelector(name);
  const lanes = find(".lanes");
  const clouds = Array.from(stage.querySelectorAll(".cloud"));
  const plane = find(".screen .mark");
  const sign = find(".sign");
  const badge = find(".badge");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const STEP = 0.1; // Seconds in one bar of a lane
  let name = "player";
  let scene = scenes[name];
  let now = 0;
  let running = false;
  let last;

  const latest = (list, at) => list.findLast(([time]) => time <= at);
  const draw = (lane) => {
    const top = Math.max(...scene[lane]);
    const count = Math.ceil(scene.duration / STEP);
    const bars = Array.from({ length: count }, (_, i) => {
      const height = ((scene[lane][i] ?? 0) / top) * 20;
      return `<rect x="${i}" y="${20 - height}" width="0.72" height="${height}"/>`;
    });
    const svg = find(`.lanes .${lane}`);
    svg.setAttribute("viewBox", `0 0 ${count} 20`);
    svg.innerHTML = bars.join("");
    return Array.from(svg.children);
  };
  let bars;

  let flown;

  // How much of the recording was sent as moving video, so that the clouds stop when it does
  const near = (lane, tick) =>
    scene[lane].slice(Math.max(0, tick - 1), tick + 2).reduce((a, b) => a + b, 0);
  const moves = (tick) => tick < 2 || tick > scene.video.length - 3 || near("video", tick) > 3;

  function show() {
    const tick = Math.min(Math.floor(now / STEP), scene.video.length - 1);
    for (const lane of bars) lane.forEach((bar, i) => bar.classList.toggle("past", i < now / STEP));
    const on = now > 0 && now < scene.duration;
    const moving = moves(tick);
    const lost = on && !moving && scene.connections > 1;
    const paused = on && !moving && !lost;
    const muted = on && moving && tick > 1 && tick < scene.audio.length - 2 && !near("audio", tick);
    const [, position, file, loops] = latest(scene.samples, now) ?? scene.samples[0];
    stage.dataset.state = !on ? "off" : lost ? "lost" : "live";
    badge.textContent = !on ? "Offline" : lost ? "Connection lost" : "Live";
    sign.textContent = paused ? "Paused" : muted ? "Muted" : loops ? `Round ${loops + 1}` : "";
    sign.hidden = !on || !sign.textContent;
    find(".seek b").textContent = file;
    find(".seek span").textContent = `at ${position.toFixed(1)} s`;
    find(".deck-time b").textContent = now.toFixed(1);

    const smooth = flown[tick] + (moving && on ? now - tick * STEP : 0);
    const width = find(".screen").clientWidth;
    clouds.forEach((cloud, i) => {
      const path = width + 140;
      const x = (((i * path) / 2.6 - smooth * (70 + i * 25)) % path + path) % path;
      cloud.style.transform = `translateX(${x - 130}px)`;
    });
    plane.style.transform = `translate(${Math.sin(smooth * 1.7) * 6}px, ${Math.cos(smooth * 2.3) * 7}px)`;

    const line = on || now >= scene.duration ? latest(scene.lines, now)?.[1] : 0;
    for (const node of stage.querySelectorAll(`#stage-${name} .ln`)) {
      node.classList.toggle("on", +node.dataset.n === line);
    }
  }

  function frame(time) {
    if (!running) return;
    now = Math.min(scene.duration, now + (time - last) / 1000);
    last = time;
    show();
    if (now >= scene.duration) toggle(false);
    else requestAnimationFrame(frame);
  }

  function toggle(on) {
    running = on;
    stage.classList.toggle("playing", on);
    find(".play").setAttribute("aria-pressed", on);
    find(".play span").textContent = on ? "Pause" : now >= scene.duration ? "Play again" : "Play the recording";
    if (!on) return;
    if (now >= scene.duration) now = 0;
    last = performance.now();
    requestAnimationFrame(frame);
  }

  function choose(next) {
    name = next;
    scene = scenes[name];
    bars = [draw("video"), draw("audio")];
    flown = [0];
    for (let i = 0; i < scene.video.length; i++) flown.push(flown[i] + (moves(i) ? STEP : 0));
    find(".deck-time i").textContent = scene.duration.toFixed(1);
    now = 0;
    show();
  }

  find(".play").addEventListener("click", () => toggle(!running));
  stage.addEventListener("tab", ({ detail }) => {
    choose(detail);
    toggle(!still.matches);
  });
  const jump = (event) => {
    const box = find(".lanes .video").getBoundingClientRect();
    now = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)) * scene.duration;
    show();
  };
  lanes.addEventListener("pointerdown", (event) => {
    lanes.setPointerCapture(event.pointerId);
    jump(event);
  });
  lanes.addEventListener("pointermove", (event) => lanes.hasPointerCapture(event.pointerId) && jump(event));

  choose(name);
  // It starts once, when most of it can be seen
  if (!still.matches) {
    const seen = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        seen.disconnect();
        if (!now) toggle(true);
      },
      { threshold: 0.6 },
    );
    seen.observe(find(".deck"));
  }
  document.addEventListener("visibilitychange", () => (last = performance.now()));

  // What do you have?

  const fix = document.querySelector(".fix");
  const files = JSON.parse(fix.querySelector("script").textContent);
  const answer = fix.querySelector("output");
  const key = () => ["container", "video", "audio"].map((part) => fix.querySelector(`[name="${part}"]:checked`).value);

  function advise() {
    const [container] = key();
    // Not every codec fits in every container
    for (const part of ["video", "audio"]) {
      const at = part === "video" ? 1 : 2;
      for (const input of fix.querySelectorAll(`[name="${part}"]`)) {
        const picked = key();
        picked[at] = input.value;
        input.disabled = at === 1
          ? !Object.keys(files).some((name) => name.startsWith(`${container}/${input.value}/`))
          : !(picked.join("/") in files);
      }
      const checked = fix.querySelector(`[name="${part}"]:checked`);
      if (checked.disabled) fix.querySelector(`[name="${part}"]:not(:disabled)`).checked = true;
    }
    const command = files[key().join("/")];
    const head = document.createElement("b");
    const text = document.createElement("p");
    if (!command) {
      head.textContent = "Publish it as it is.";
      text.textContent = "Nothing is encoded, so it costs almost no processor time.";
      const code = document.createElement("pre");
      code.textContent = `tgrtmp.publish("video.${container}", url, key)`;
      answer.replaceChildren(head, text, code);
      return;
    }
    const encodes = command.includes("libx264");
    head.textContent = "Convert it once, before you publish.";
    text.textContent = encodes
      ? "The picture has to be encoded again, which takes a while."
      : command.includes("-c copy")
        ? "Nothing is encoded, only the container changes, so it is quick."
        : "Only the sound is encoded again. The picture stays as it is, so it is quick.";
    const code = document.createElement("pre");
    code.textContent = command;
    answer.replaceChildren(head, text, code);
  }
  fix.addEventListener("change", advise);
  advise();
}
