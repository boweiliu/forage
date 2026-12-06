// Monothinker's page: capture frames from a screen recording (or from files the
// person drops in), send them to be read, then render the number and the post they
// came for. Everything the browser does with pixels happens here; the service only
// ever sees small JPEGs.

const config = JSON.parse(document.body.dataset.config || "{}");
const MAX_FRAMES = config.max_frames || 10;
const MAX_EDGE = 760;
const THINK_LINES = [
  "Sorting each frame into a lane…",
  "Counting how many worlds showed up…",
  "Looking for what never appeared…",
  "Writing the headline…",
];

const state = { frames: [], record: null, timer: null, stream: null, busy: false };

const $ = (selector) => document.querySelector(selector);
const views = {
  intro: $("#view-intro"),
  capture: $("#view-capture"),
  thinking: $("#view-thinking"),
  result: $("#view-result"),
};

function show(name) {
  Object.entries(views).forEach(([key, element]) => {
    element.hidden = key !== name;
  });
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function setStatus(text, isError = false) {
  const element = $("#capture-status");
  element.textContent = text || "";
  element.classList.toggle("is-error", Boolean(isError));
}

async function jpegFromCanvas(canvas) {
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
}

function fitCanvas(sourceWidth, sourceHeight) {
  const scale = Math.min(1, MAX_EDGE / Math.max(sourceWidth, sourceHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(sourceWidth * scale));
  canvas.height = Math.max(1, Math.round(sourceHeight * scale));
  return canvas;
}

function addFrame(blob) {
  if (!blob || state.frames.length >= MAX_FRAMES) return false;
  state.frames.push({ blob, url: URL.createObjectURL(blob) });
  renderFilmstrip();
  return true;
}

function renderFilmstrip() {
  const strip = $("#filmstrip");
  strip.innerHTML = "";
  if (!state.frames.length) {
    strip.innerHTML = '<span class="empty">Nothing captured yet.</span>';
  } else {
    state.frames.forEach((frame, index) => {
      const image = document.createElement("img");
      image.src = frame.url;
      image.alt = `Frame ${index + 1}`;
      strip.append(image);
    });
  }
  $("#read-feed").disabled = state.frames.length === 0;
  $("#live-count").textContent = String(state.frames.length);
}

function clearFrames() {
  state.frames.forEach((frame) => URL.revokeObjectURL(frame.url));
  state.frames = [];
  renderFilmstrip();
}

function stopRecording() {
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  }
  if (state.stream) {
    state.stream.getTracks().forEach((track) => track.stop());
    state.stream = null;
  }
  $("#recording-panel").hidden = true;
  $("#record-preview").srcObject = null;
  if (state.frames.length) setStatus(`${state.frames.length} frames captured.`);
}

// --- capture from a live screen recording ------------------------------------

async function startRecording() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    setStatus("This browser can't record a screen here — drop screenshots or a screen recording instead.", true);
    $("#file-input").click();
    return;
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 10 }, audio: false });
  } catch (error) {
    setStatus("Recording was declined. You can drop screenshots or a screen recording instead.", true);
    return;
  }
  clearFrames();
  state.stream = stream;
  const video = $("#record-preview");
  video.srcObject = stream;
  await video.play().catch(() => {});
  $("#recording-panel").hidden = false;
  setStatus("Scroll your feed while it records.");

  const canvas = fitCanvas(video.videoWidth || 720, video.videoHeight || 1280);
  const context = canvas.getContext("2d");
  const grab = async () => {
    if (!state.stream || !video.videoWidth) return;
    if (state.frames.length >= MAX_FRAMES) {
      stopRecording();
      setStatus(`That's the ${MAX_FRAMES} frames we keep. Hit read my feed.`);
      return;
    }
    canvas.width = fitCanvas(video.videoWidth, video.videoHeight).width;
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    addFrame(await jpegFromCanvas(canvas));
  };
  state.timer = setInterval(grab, 600);
  stream.getVideoTracks()[0].addEventListener("ended", stopRecording);
  setTimeout(grab, 250);
  setTimeout(() => {
    if (state.stream) {
      stopRecording();
      setStatus(`Stopped after 20 seconds with ${state.frames.length} frames.`);
    }
  }, 20000);
}

// --- capture from files ------------------------------------------------------

async function frameFromImageFile(file) {
  const bitmap = await createImageBitmap(file);
  const canvas = fitCanvas(bitmap.width, bitmap.height);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  return jpegFromCanvas(canvas);
}

async function framesFromVideoFile(file) {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.src = url;
  video.muted = true;
  video.playsInline = true;
  await new Promise((resolve, reject) => {
    video.addEventListener("loadeddata", resolve, { once: true });
    video.addEventListener("error", () => reject(new Error("this file would not play")), { once: true });
    setTimeout(() => reject(new Error("this file took too long to open")), 12000);
  });
  video.playbackRate = 2;
  await video.play().catch(() => {});
  const canvas = fitCanvas(video.videoWidth || 720, video.videoHeight || 1280);
  const context = canvas.getContext("2d");
  const collected = [];
  const deadline = Date.now() + 14000;
  while (collected.length < MAX_FRAMES && Date.now() < deadline) {
    canvas.width = fitCanvas(video.videoWidth, video.videoHeight).width;
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    collected.push(await jpegFromCanvas(canvas));
    await new Promise((resolve) => setTimeout(resolve, 550));
    if (video.ended) break;
  }
  video.pause();
  URL.revokeObjectURL(url);
  return collected;
}

async function handleFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  clearFrames();
  setStatus("Pulling frames out…");
  let added = 0;
  for (const file of files) {
    if (state.frames.length >= MAX_FRAMES) break;
    try {
      if (file.type.startsWith("video/")) {
        const blobs = await framesFromVideoFile(file);
        blobs.forEach((blob, index) => {
          // Spread a long recording across the whole run of it rather than its first second.
          const step = Math.max(1, Math.ceil(blobs.length / Math.max(1, MAX_FRAMES - state.frames.length)));
          if (index % step === 0) added = addFrame(blob) ? added + 1 : added;
        });
      } else if (file.type.startsWith("image/")) {
        added = addFrame(await frameFromImageFile(file)) ? added + 1 : added;
      }
    } catch (error) {
      setStatus(`${file.name}: ${error.message || "could not be read"}.`, true);
    }
  }
  if (added) {
    setStatus(`${added} frame${added === 1 ? "" : "s"} ready.`);
  } else if (!state.frames.length) {
    setStatus("No frames came out of that. Screenshots are the surest bet.", true);
  }
}

function trimToEvenSpread() {
  if (state.frames.length <= MAX_FRAMES) return;
  const kept = [];
  const step = state.frames.length / MAX_FRAMES;
  for (let index = 0; index < MAX_FRAMES; index += 1) kept.push(state.frames[Math.floor(index * step)]);
  state.frames.forEach((frame) => URL.revokeObjectURL(frame.url));
  state.frames = kept;
  renderFilmstrip();
}

// --- reading -----------------------------------------------------------------

async function readFeed() {
  if (!state.frames.length || state.busy) return;
  state.busy = true;
  show("thinking");
  const thinkLine = $("#think-line");
  thinkLine.textContent = THINK_LINES[0];
  const thumbs = $("#think-thumbs");
  thumbs.innerHTML = "";
  state.frames.slice(0, 6).forEach((frame) => {
    const image = document.createElement("img");
    image.src = frame.url;
    thumbs.append(image);
  });
  const rotate = setInterval(() => {
    thinkLine.textContent = THINK_LINES[Math.floor(Math.random() * THINK_LINES.length)];
    Array.from(thumbs.children).forEach((image, index) => {
      image.classList.toggle("seen", index < Math.floor(Math.random() * thumbs.children.length));
    });
  }, 1700);

  const body = new FormData();
  state.frames.forEach((frame, index) => body.append("frames", frame.blob, `frame-${index + 1}.jpg`));
  if (config.platform_hint) body.append("platform_hint", config.platform_hint);

  try {
    // demo: the query string carries ?read=<seconds> to the replay, to change how long the reading screen shows.
    const response = await fetch("/api/analyze" + (config.demo ? location.search : ""), { method: "POST", body });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "the reader could not finish");
    state.record = payload;
    show("result");
    renderResult(payload);
  } catch (error) {
    show("capture");
    setStatus(`${error.message}. Try again, or with fewer frames.`, true);
  } finally {
    clearInterval(rotate);
    state.busy = false;
  }
}

// --- the post, built the same way the share page builds it -------------------

function stripOf(record) {
  return (record.reads || []).slice(0, 10).map((read) => read.emoji || "").join("");
}

function mixOf(record, limit = 3) {
  return (record.lanes || [])
    .slice(0, limit)
    .map((lane) => `${Math.round(lane.share * 100)}% ${lane.label.toLowerCase()}`)
    .join(" · ");
}

function postText(record, url) {
  const lines = [`monothinker ${record.diversity}/100`, stripOf(record), mixOf(record)];
  if (record.headline) lines.push(`\u201c${record.headline}\u201d`);
  lines.push(`how monothinker is your feed? ${url}`);
  return lines.filter((line) => line.trim()).join("\n");
}

// --- the result --------------------------------------------------------------

function renderResult(record) {
  const shareUrl = `${location.origin}/s/${record.id}`;
  const post = postText(record, shareUrl);
  const body = $("#result-body");
  body.innerHTML = `
    <div class="result-head">
      <div class="eyebrow">${record.unit === "conversations" ? "your chats, read" : "your feed, read"}</div>
      <h2 class="result-headline">${esc(record.headline)}</h2>
      <p class="result-summary">${esc(record.summary)}</p>
    </div>

    <article class="post-card" aria-label="The post you can share">
      <div class="post-top">
        <span class="post-brand">monothinker</span>
        <span class="post-score">${record.diversity}<span class="post-outof">/100</span></span>
        <span class="post-tier">${esc(record.tier)}</span>
      </div>
      <div class="strip" aria-hidden="true">${(record.reads || []).slice(0, 10).map((read) => `<span>${read.emoji}</span>`).join("")}</div>
      <div class="post-mix">${esc(mixOf(record, 4))}</div>
      <p class="post-line">“${esc(record.headline)}”</p>
      <div class="post-invite">how monothinker is your feed? <span>${esc(location.host)}</span></div>
    </article>

    <div class="share-row">
      <button class="btn" id="copy-post" type="button">Copy the post</button>
      <a class="btn outline" id="post-to-x" href="${esc(xIntent(post, shareUrl))}" rel="noopener">Post to X</a>
      <button class="btn outline" id="native-share" type="button">Share…</button>
      <button class="btn outline" id="download-card" type="button">Download the card</button>
      <button class="btn outline" id="copy-link" type="button">Copy link</button>
      <a class="btn outline" href="/s/${record.id}" rel="noopener">Open share page</a>
    </div>
    <p class="share-note" id="share-note"></p>
    <pre class="post-preview" aria-label="the post text">${esc(post)}</pre>

    <div class="detail-grid">
      <div class="panel">
        <div class="section-label">What your feed is made of</div>
        <div class="lanes">
          ${record.lanes
            .map(
              (lane, index) => `<div class="lane${index === 0 ? " first" : ""}">
                <span class="lane-emoji" aria-hidden="true">${lane.emoji || ""}</span>
                <span class="lane-name">${esc(lane.label)}</span>
                <span class="lane-share">${Math.round(lane.share * 100)}%</span>
                <div class="lane-bar"><i style="width:${Math.max(2, Math.round(lane.share * 100))}%"></i></div>
              </div>`,
            )
            .join("")}
        </div>
      </div>
      <div class="panel">
        <div class="section-label">Never showed up</div>
        <ul class="chips">${record.unseen.map((item) => `<li>${esc(item)}</li>`).join("") || "<li>nothing left out</li>"}</ul>
        <div class="section-label">The reading</div>
        <p class="panel-note">${esc(record.tier_note)}</p>
        <p class="panel-note">${esc(record.summary)}</p>
      </div>
    </div>

    <div class="cta-card">
      <h3>Same feed tomorrow? Forage hands you a different one.</h3>
      <p>One new world a week, with someone who already knows the way in. ${record.nudge ? esc(record.nudge) : ""}</p>
      <a class="btn" href="${esc(config.install_url)}" rel="noopener">Install Forage</a>
    </div>

    ${record.frames.length ? `<details class="frames-detail">
      <summary>Show the ${record.frames.length} frames it read</summary>
      <div class="frames">
        ${record.frames
          .map(
            (name, index) =>
              `<figure><img src="/api/records/${record.id}/frames/${encodeURIComponent(name)}" alt="Frame ${index + 1}" loading="lazy"><figcaption>${record.reads[index] ? record.reads[index].emoji : index + 1}</figcaption></figure>`,
          )
          .join("")}
      </div>
    </details>` : ""}

    <div class="result-actions">
      <button class="btn outline" id="again" type="button">Read another feed</button>
    </div>`;

  wireResult(record, shareUrl, post);
}

function xIntent(post, url) {
  const text = post.replace(url, "").trim();
  return `https://twitter.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(url)}`;
}

function wireResult(record, shareUrl, post) {
  const note = $("#share-note");
  const say = (text) => {
    note.textContent = text;
  };

  $("#copy-post").addEventListener("click", async () => {
    say((await copyText(post)) ? "Post copied. Paste it anywhere." : post);
  });

  $("#copy-link").addEventListener("click", async () => {
    say((await copyText(shareUrl)) ? "Link copied." : shareUrl);
  });

  $("#native-share").addEventListener("click", async () => {
    try {
      const blob = await cardBlob(record);
      const file = new File([blob], `monothinker-${record.diversity}.png`, { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ text: post, files: [file] });
      } else if (navigator.share) {
        await navigator.share({ text: post });
      } else {
        say("This browser can't share directly. Copy the post instead.");
      }
    } catch (error) {
      if (error.name !== "AbortError") say(`Sharing did not go through: ${error.message}`);
    }
  });

  $("#download-card").addEventListener("click", async () => {
    say("Drawing your card…");
    try {
      const blob = await cardBlob(record);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `monothinker-${record.diversity}-${record.id}.png`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 4000);
      say("Card saved. It's the square one, for the feed.");
    } catch (error) {
      say(`The card would not draw: ${error.message}`);
    }
  });

  $("#again").addEventListener("click", () => {
    clearFrames();
    setStatus("");
    show("capture");
  });
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

// --- the shareable card, drawn on a canvas -----------------------------------

const CARD = { width: 1080, height: 1350, margin: 72 };
const LANE_COLORS = ["#c6ef6b", "#f5baa2", "#b2c9f3", "#f4f6ed", "#9dc24f", "#cfd7c4"];
const EMOJI_FONT = '"Apple Color Emoji", "Noto Color Emoji", "Segoe UI Emoji", sans-serif';

function wrapText(context, text, maxWidth, maxLines) {
  const words = String(text).split(/\s+/);
  const lines = [];
  let line = "";
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (context.measureText(candidate).width > maxWidth && line) {
      lines.push(line);
      line = word;
      if (lines.length === maxLines) break;
    } else {
      line = candidate;
    }
  }
  if (lines.length < maxLines && line) lines.push(line);
  return lines;
}

function plateMark(context, cx, cy, radius, lanes) {
  context.save();
  context.beginPath();
  context.arc(cx, cy, radius, 0, Math.PI * 2);
  context.arc(cx, cy, radius * 0.84, 0, Math.PI * 2, true);
  context.fillStyle = "#c6ef6b";
  context.fill();
  let angle = -Math.PI / 2;
  const gap = 0.045;
  lanes.slice(0, 5).forEach((lane, index) => {
    const sweep = Math.max(0.02, lane.share * Math.PI * 2);
    context.beginPath();
    context.moveTo(cx, cy);
    context.arc(cx, cy, radius * 0.78, angle + gap, angle + sweep - gap);
    context.closePath();
    context.fillStyle = LANE_COLORS[index % LANE_COLORS.length];
    context.fill();
    angle += sweep;
  });
  context.restore();
}

async function cardBlob(record) {
  if (document.fonts && document.fonts.ready) {
    await document.fonts.load('700 200px "Space Grotesk"');
    await document.fonts.load('400 40px "DM Sans"');
  }
  const canvas = document.createElement("canvas");
  canvas.width = CARD.width;
  canvas.height = CARD.height;
  const context = canvas.getContext("2d");
  const left = CARD.margin;
  const right = CARD.width - CARD.margin;

  context.fillStyle = "#171c19";
  context.fillRect(0, 0, CARD.width, CARD.height);

  // brand
  plateMark(context, left + 30, 108, 30, record.lanes);
  context.font = '700 44px "Space Grotesk", sans-serif';
  context.fillStyle = "#f4f6ed";
  context.textBaseline = "middle";
  context.fillText("monothinker", left + 84, 110);
  context.font = '400 22px "DM Sans", sans-serif';
  context.fillStyle = "#8f9a8a";
  context.textAlign = "right";
  context.fillText("THE FEED TEST", right, 110);
  context.textAlign = "left";

  // the strip: one square per frame
  const strip = (record.reads || []).slice(0, 10);
  context.textBaseline = "alphabetic";
  context.font = `74px ${EMOJI_FONT}`;
  const slot = strip.length ? Math.min(96, (right - left) / strip.length) : 0;
  strip.forEach((read, index) => {
    context.fillText(read.emoji, left + index * slot + slot * 0.06, 360);
  });

  // the score
  context.font = '700 210px "Space Grotesk", sans-serif';
  context.fillStyle = "#c6ef6b";
  context.fillText(`${record.diversity}`, left - 6, 640);
  const width = context.measureText(`${record.diversity}`).width;
  context.font = '700 46px "Space Grotesk", sans-serif';
  context.fillStyle = "#f4f6ed";
  context.fillText("/100", left - 6 + width + 14, 640);

  context.font = '700 76px "Space Grotesk", sans-serif';
  context.fillStyle = "#f4f6ed";
  context.fillText(record.tier, left, 740);

  context.font = '400 30px "DM Sans", sans-serif';
  context.fillStyle = "#a9b2a6";
  context.fillText(mixOf(record, 3), left, 800);

  // the line that did the work
  context.font = '700 50px "Space Grotesk", sans-serif';
  const lines = wrapText(context, `\u201c${record.headline}\u201d`, right - left, 2);
  lines.forEach((line, index) => {
    context.fillStyle = "#f4f6ed";
    context.fillText(line, left, 906 + index * 60);
  });

  // the three widest lanes
  const barTop = 906 + lines.length * 60 + 40;
  const lanes = record.lanes.slice(0, 3);
  context.font = `34px ${EMOJI_FONT}`;
  lanes.forEach((lane, index) => {
    const y = barTop + index * 70;
    context.fillText(lane.emoji || "", left, y);
    context.font = '400 28px "DM Sans", sans-serif';
    context.fillStyle = "#e6ebe0";
    context.fillText(lane.label, left + 52, y);
    context.textAlign = "right";
    context.fillStyle = "#a9b2a6";
    context.fillText(`${Math.round(lane.share * 100)}%`, right, y);
    context.textAlign = "left";
    context.fillStyle = "#2c372a";
    context.fillRect(left + 52, y + 12, right - left - 52, 10);
    context.fillStyle = LANE_COLORS[index % LANE_COLORS.length];
    context.fillRect(left + 52, y + 12, Math.max(10, (right - left - 52) * lane.share), 10);
    context.font = `34px ${EMOJI_FONT}`;
  });

  // the invitation
  context.fillStyle = "#35402f";
  context.fillRect(left, CARD.height - 150, right - left, 1);
  context.font = '700 38px "Space Grotesk", sans-serif';
  context.fillStyle = "#f4f6ed";
  context.fillText("how monothinker is your feed?", left, CARD.height - 82);
  context.font = '400 24px "DM Sans", sans-serif';
  context.fillStyle = "#a9b2a6";
  context.textAlign = "right";
  context.fillText(location.host, right, CARD.height - 84);
  context.textAlign = "left";

  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("the canvas came back empty"))), "image/png");
  });
}

// --- wiring ------------------------------------------------------------------

function applyConfig() {
  ["#install-top", "#install-foot"].forEach((selector) => {
    const link = $(selector);
    if (link && config.install_url) link.href = config.install_url;
  });
  const maxFrames = $("#max-frames");
  if (maxFrames) maxFrames.textContent = String(MAX_FRAMES);
}

async function startSample() {
  show("capture");
  clearFrames();
  setStatus("Loading the sample feed…");
  try {
    const response = await fetch("/api/sample");
    const payload = await response.json();
    for (const path of payload.frames.slice(0, MAX_FRAMES)) {
      const blob = await (await fetch(path)).blob();
      addFrame(blob);
    }
    setStatus(`${state.frames.length} frames from the sample feed.`);
  } catch (error) {
    setStatus(`The sample feed would not load: ${error.message}`, true);
  }
}

function wire() {
  applyConfig();
  $("#start-recording").addEventListener("click", () => {
    // demo: no screen-share prompt; the captured sample feed stands in for the recording.
    if (config.demo) return startSample();
    show("capture");
    startRecording();
  });
  $("#start-sample").addEventListener("click", startSample);
  // demo: same stand-in as above.
  $("#record-screen").addEventListener("click", config.demo ? startSample : startRecording);
  $("#stop-recording").addEventListener("click", () => {
    stopRecording();
    setStatus(`${state.frames.length} frames captured.`);
  });
  $("#choose-files").addEventListener("click", () => $("#file-input").click());
  $("#file-input").addEventListener("change", async (event) => {
    await handleFiles(event.target.files);
    trimToEvenSpread();
    event.target.value = "";
  });
  $("#read-feed").addEventListener("click", readFeed);
  $("#reset-frames").addEventListener("click", () => {
    clearFrames();
    setStatus("");
  });

  const dropzone = $("#dropzone");
  ["dragenter", "dragover"].forEach((name) =>
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-over");
    }),
  );
  ["dragleave", "drop"].forEach((name) =>
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-over");
    }),
  );
  dropzone.addEventListener("drop", async (event) => {
    const files = event.dataTransfer?.files;
    if (files && files.length) {
      await handleFiles(files);
      trimToEvenSpread();
    }
  });
  window.addEventListener("beforeunload", () => state.stream?.getTracks().forEach((track) => track.stop()));
  renderFilmstrip();
}

wire();
