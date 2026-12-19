"use strict";

const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? "—").replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
const num = (value, digits) => Number.isFinite(value)
  ? value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits ?? 5 }) : "—";
const angle = value => Number.isFinite(value) ? num(value) + "°" : "—";
const volume = value => num(value, 3);
const delta = (n, precision = 3) => (n > 0 ? "+" : "") + num(n, precision);
const badge = (label, tone = "") => `<span class="badge ${tone}">${esc(label)}</span>`;
const empty = message => `<p class="empty">${esc(message)}</p>`;
const check = value => value === true ? '<strong class="green" aria-label="Yes">✓</strong>'
  : value === false ? '<strong class="red" aria-label="No">✕</strong>' : "—";
const table = (headers, rows) => `<table><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;
const selected = (group, test) => $(group).querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", test(b)));
let data = {}, filter = "All", runKey = "full_context";

applyTheme(savedTheme);
$("#theme").onclick = event => {
  const button = event.target.closest("[data-mode]");
  if (!button) return;
  savedTheme = button.dataset.mode;
  applyTheme(savedTheme);
  try { localStorage.setItem("motionproof-theme", savedTheme); } catch {}
};
systemTheme.addEventListener("change", () => {
  if (!savedTheme) applyTheme();
});
window.addEventListener("storage", event => {
  if (event.key === "motionproof-theme" || event.key === null) {
    savedTheme = event.newValue;
    applyTheme(savedTheme);
  }
});

const links = [...document.querySelectorAll("nav a")];
const sections = links.map(link => $(link.hash));
function markSection() {
  const atEnd = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
  const index = atEnd ? links.length-1 : sections.findLastIndex(el => el.getBoundingClientRect().top <= 125);
  if (links[index]?.hasAttribute("aria-current")) return;
  links.forEach((link,i) => {
    if (i === index) link.setAttribute("aria-current","location");
    else link.removeAttribute("aria-current");
  });
}
window.addEventListener("scroll", markSection, {passive:true});

const film = $("#testFilm");
const video = film.querySelector("video");
const tests = [
  {
    file:"wheel_rotation_compare", name:"Wheel hubs", point:[57,76], result:"6 of 6 flanges stay still",
    caption:"The bolts cut through the stationary flange, then line up again at 120°. The right side shows the 24-edit reference fix. The chart below measures Savant’s separate six-edit repair."
  },
  {
    file:"solar_tilt_detach", name:"Solar wing", point:[48,30], result:"Actuator pulls free",
    caption:"Savant flagged a missing sliding joint. SolidCraft measured the port actuator eye’s overlap with the wing bracket falling from 242.6 mm³ to zero by 12°. Both wings lost contact at all four attachments."
  },
  {
    file:"elbow_clash", name:"Arm elbow", point:[36,37], result:"Overlap grows by 132.3 mm³",
    caption:"Savant flagged a clash between the elbow and shoulder links. As the elbow bends to 30°, SolidCraft measures their overlap increasing from 1,072.3 to 1,204.6 mm³."
  },
  {
    file:"tool_tilt_clash", name:"Tool wrist", point:[21,48], result:"Overlap reaches 2.74×",
    caption:"Savant flagged static wrist interference. In this separate SolidCraft test, the fork’s overlap with the wrist grows from 41.9 to 115.0 mm³ as the tool tilts to 30°."
  },
  {
    file:"failed_drives_frozen", name:"Turret and dish", point:[69,25], result:"4 commands, no motion",
    caption:"Savant flagged four failed drives. This replay illustrates the recorded SolidCraft responses. All four axes returned moved=false and unconnected. The moving needles show commands, not measured motion."
  }
];
let currentTest = 0;
let playAll = false;
function playTest(index, sequence = false) {
  currentTest = index;
  playAll = sequence;
  const test = tests[index];
  $("#filmTitle").textContent = test.name;
  $("#filmCaption").textContent = test.caption;
  $("#position").textContent = (sequence ? "Playing all · " : "") + (index + 1) + " / " + tests.length;
  video.src = "../assets/demo/" + test.file + ".mp4";
  if (!film.open) film.showModal();
  video.play().catch(() => { /* Native playback controls remain available. */ });
}
tests.forEach(({file,name,result,point}, index) => {
  const pin = document.createElement("button");
  pin.textContent = index + 1;
  pin.title = "Play " + name;
  pin.setAttribute("aria-label", pin.title);
  pin.style.left = point[0] + "%";
  pin.style.top = point[1] + "%";
  const clip = document.createElement("button");
  clip.innerHTML = `<span class="still"><img src="../assets/demo/${file}.jpg" alt=""><span>▶ 5s</span></span>
    <strong><i>${index+1}</i>${name}</strong><small>${result}</small>`;
  for (const button of [pin, clip]) {
    button.setAttribute("aria-haspopup", "dialog");
    button.onclick = () => playTest(index);
  }
  $("#pins").append(pin);
  $("#clips").append(clip);
});
$("#playTest").onclick = () => playTest(0, true);
$("#previousTest").onclick = () => playTest((currentTest + tests.length - 1) % tests.length, playAll);
$("#nextTest").onclick = () => playTest((currentTest + 1) % tests.length, playAll);
video.onended = () => {
  if (film.open && playAll && currentTest + 1 < tests.length) playTest(currentTest + 1, true);
};
film.onclose = () => video.pause();
film.onclick = event => {
  if (event.target === film) film.close();
};

let wheelHeading = $("#motion h2").textContent, wheelStory = $("#motion p").textContent;
function overview() {
  const full = data.runs?.full_context;
  const rag = data.runs?.rag_baseline;
  const wheels = data.baseline_cad?.wheels ?? [];
  const total = wheels.length;

  const found = full?.cad_score?.wheels_found;
  const compared = [rag,full].every(r => r?.status === "completed" && Number.isInteger(r.cad_score?.wheels_found));
  const allSix = full?.status === "completed" && found === 6 && total === 6
    && wheels.every(w => w.has_motion_inconsistency);
  const fixed = allSix && wheels.every(w => {
    const result = data.patched_cad?.wheels?.find(p => p.joint === w.joint);
    return result?.bolt_delta_max_mm3 === 0 && result.sweep?.length === 5
      && result.sweep.every(s => s.bolt_x_flange_complete && (s.angle_deg === 0 || s.drive?.moved));
  });
  $("#solidCount").textContent = num(data.baseline_cad?.eval?.bodies_total ?? 1395);
  $("#pageCount").textContent = num(data.specs_manifest?.total_pages ?? 415);
  $("#tokenCount").textContent = num(full?.prompt_tokens);
  const wheelRow = (label,n) => `<div><span>${label}</span>
    <span class="wheels" aria-hidden="true">${wheels.map((_,i) =>
      `<i class="${i<n ? "found" : ""}"></i>`).join("")}</span>
    <b>${num(n)}/${total}</b> wheels identified</div>`;
  $("#coverage").innerHTML = compared && total
    ? wheelRow("With excerpts",rag.cad_score.wheels_found) + wheelRow("With full context",found) : "";
  wheelHeading = fixed ? "From finding to verified repair" : "What happens when the wheel turns?";
  wheelStory = fixed
    ? "At 30°, the wheel bolts cut into the stationary flange. At 120°, they line up with the next holes, hiding the fault. Savant’s six edits made the flanges rotate with the wheels. SolidCraft verified all six at five angles each."
    : "The bolts should stay in their holes as the wheel turns. Drag the divider to compare the two designs.";
  $("#testCaption").innerHTML = fixed
    ? "<b>Visual vs. Chart</b> Slider/video show the 24-edit reference fix (flange + D-shaft + barrel + screw). The chart plots Savant’s autonomous 6-edit Round 2 fix (flat 25.918 mm³ across all 6 wheels)."
    : "<b>Measurements</b> The chart shows one wheel. Reference values appear when a motion report is unavailable.";
  $("#method").textContent = compared
    ? `Both runs used the same model and question. The first saw part of the design and 18 selected pages. The second saw the complete rover and all 12 documents together (${num(full.prompt_tokens)} input tokens).`
    : "Both runs use the same prompt. The retrieval baseline uses selected excerpts. The full run uses the complete design and document set.";
  if (compared && rag.cad_score.wheels_found === 1 && allSix) {
    $("#method").textContent += " The excerpt run inferred the fault might repeat. With full context, Savant identified the specific parts at all six wheels.";
  }
  const repair = full?.round2_repair;
  $("#scope").hidden = !repair;
  if (repair) {
    $("#scope").textContent = `Repair check · SolidCraft rejected ${num(full.round1_patch_rejected)} initial edits because they referenced the wrong features. After feedback, Savant corrected the part IDs and SolidCraft applied ${num(repair.applied_edits)} edits. The full drivetrain check requires 24, including the shafts, barrels and screws.`;
  }
}

// Coordinates refer to the original CAD exports. Each view links to the recorded
// findings it illustrates. The full image stays available in the enlarged viewer.
const views = [
  {file:"flange30_before", label:"Flange", title:"Hub flange · 30°"},
  {
    file:"solar30_before", label:"Solar wings", title:"Solar tilt · 30°",
    crop:[0, 0, 1200, 900], target:[670,175,72], size:[1200,900],
    image:"The red rod ends in midair above the blue panel. The pin at its tip should stay attached to the wing.",
    headline:"Both solar wings pulled away from their supports",
    story:"As each wing tilted, the rod that should lift it stayed with the chassis. Savant found that the model lacked a joint that lets the rod slide.",
    summary:"All four rod ends lost contact as the two panels tilted.",
    kind:"Motion test", source:"Both runs", ids:[["F7","Solar actuator"]],
    facts:[["Wing tilt","0° → ±30°"],["Rod ends affected","4 of 4"],["Overlap per attachment","242.63 → 0 mm³"]],
    takeaway:"The rods also crossed into the frame. Savant proposed letting each rod slide inside its cylinder so it can follow the wing.",
    note:"SolidCraft measured both wings. The opposite signs reflect the two directions of tilt. The proposed joint still needs testing."
  },
  {
    file:"hero_iso", label:"Sensor turret", title:"Sensor turret · Isometric",
    crop:[300,45,735,575], target:[765,230,65],
    image:"The black camera bar sits on the tall mast beside the dish. It should turn sideways and tilt up or down.",
    headline:"The rover couldn’t aim its cameras",
    story:"Savant checked what happened when the rover tried to turn and tilt its cameras. The sensor head stayed still both times.",
    summary:"The camera head failed both the turn and tilt tests.",
    kind:"Failed drives", source:"Both runs", ids:[["F3","Turn"],["F4","Tilt"]],
    facts:[["Requested rotation","30°"],["Turn left or right","No motion"],["Tilt up or down","No motion"]],
    takeaway:"The tilt shaft also overlaps the camera support. Savant flagged that geometry for inspection alongside the missing connection to the chassis.",
    note:"SolidCraft returned moved=false for both axes. The test confirms the lack of motion. The cause still needs review."
  },
  {
    file:"side", label:"Robotic arm", title:"Robotic arm · Side",
    crop:[500,40,645,510], target:[798,231,43],
    image:"Follow the orange arm up to its first bend. The two metal links meet here at the elbow.",
    headline:"The arm’s links pushed further into each other as it bent",
    story:"Savant compared the same two pairs of parts before and after the elbow moved. Both pairs occupied more of the same space at 30°.",
    summary:"Two pairs of links overlapped more as the elbow bent.",
    kind:"Motion test", source:"Both runs", ids:[["F8","Elbow"],["F9","Shoulder and wrist"]],
    facts:[["Overlap at rest","1,072.28 mm³"],["Overlap at 30°","1,204.62 mm³"],["Increase per pair","+132.34 mm³"]],
    takeaway:"Savant also flagged the shoulder and wrist for review. Their overlaps stayed constant and could reflect how the designer simplified those joints.",
    note:"SolidCraft measured the increase on both sides of the elbow. It tells us where to check clearance before building the arm."
  },
  {
    file:"suspension_closeup", label:"Suspension", title:"Suspension · Close-up",
    crop:[60,0,1090,800], target:[659,352,68],
    image:"Look above the middle wheel where the suspension arm meets the chassis. A pivot should connect the two.",
    headline:"Six wheel assemblies had no suspension pivot in the model",
    story:"Savant found that each wheel was connected directly to the chassis in the model. That left the suspension and motor assembly free to move in any direction.",
    summary:"Six drive modules could move freely in the model.",
    kind:"Assembly review", source:"Both runs", ids:[["F2","Mounts"],["F10","Set screws"]],
    facts:[["Unconstrained drive modules","6 of 6"],["Suspension pivots defined","0"],["Proposed connection","Pivot per arm"]],
    takeaway:"Full-context Savant also matched the six hub set screws to a NASA rule about transferring torque. An engineer needs to check whether the screws or the clamps carry that load.",
    note:"The joint proposal is untested. The verifier located the set screw rule on PDF page 49, one page after Savant’s citation."
  },
  {
    file:"top", label:"Battery pack", title:"Battery bay · Top",
    crop:[315,264,650,536], target:[640,563,53],
    image:"The circle locates the battery bay under the deck. The three cells are hidden from this angle.",
    headline:"The modeled battery cells were larger than Samsung’s specs",
    story:"Savant checked the 3D model against Samsung’s datasheet. Both diameter and length exceeded the stated tolerances.",
    summary:"Cell dimensions exceeded the datasheet values. The gap was just 1.4 mm.",
    kind:"Datasheet check", source:"Full context only", ids:[["F11","Dimensions"],["F12","Spacing"]],
    facts:[["Modeled diameter × length","18.60 × 65.20 mm"],["Samsung nominal size","18.33 × 64.85 mm"],["Gap between cells","1.40 mm"]],
    takeaway:"Both runs flagged the gap. Savant found NASA tests linking wider spacing to less damage in other cells. Those tests don’t establish a safe gap for this pack.",
    note:"The verifier matched both dimensions on Samsung page 3 and three NASA quotes. The CAD cylinders may include clearance around each cell."
  },
  {
    file:"rear", label:"Antenna dish", title:"Antenna dish · Rear",
    crop:[383,147,514,402], target:[640,330,54],
    image:"The oval dish faces you at the center of the rover. Its mount should let it turn and tilt independently.",
    headline:"The communications dish couldn’t point at a target",
    story:"The dish stayed still when asked to turn or tilt. Savant checked whether it actually moved before interpreting the collision results.",
    summary:"Neither pointing axis moved when commanded.",
    kind:"Failed drives", source:"Both runs", ids:[["F5","Turn"],["F6","Tilt"]],
    facts:[["Requested rotation","30°"],["Turn left or right","No motion"],["Tilt up or down","No motion"]],
    takeaway:"A check for new collisions alone would miss this. The dish never moved, so the overlap stayed exactly the same.",
    note:"Both dish axes and both camera axes returned moved=false. Savant identified all four failures in each run."
  }
];

let currentView = 0;
// These editorial captions and finding IDs belong to the reviewed competition
// report. Do not pair them with new runs, whose IDs restart at F1.
const recorded = () => data.generated_at === "2026-12-19T04:21:07.289068+00:00"
  && data.runs?.full_context?.status === "completed" && data.runs?.rag_baseline?.status === "completed";
const evidenceLink = ([id,label],run="full_context") =>
  `<button data-finding="${id}" data-run="${run}">${esc(label)} <code>${id} ↓</code></button>`;

function renderView() {
  const view = views[currentView];
  const wheel = currentView === 0;
  const reviewed = recorded();
  $("#wheelSweep").hidden = !wheel;
  $("#viewEvidence").hidden = wheel;
  $("#wheelCaption").hidden = !wheel;
  $("#viewCaption").hidden = wheel;
  $("#motion h2").textContent = wheel ? wheelHeading : reviewed ? view.headline : view.title;
  $("#motion p").textContent = wheel ? wheelStory : reviewed ? view.story : view.image;
  if (wheel) return;

  const [x,y,r] = view.target;
  const [width,height] = view.size ?? [1280,800];
  const crop = document.body.classList.contains("enlarged") ? [0,0,width,height] : view.crop;
  $("#still").innerHTML = `<svg viewBox="${crop.join(" ")}" role="img" aria-label="${esc(view.image)}">
    <image width="${width}" height="${height}" href="../assets/views/${view.file}.png"/>
    <circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="white" stroke-width="5" vector-effect="non-scaling-stroke"/>
    <circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="#1856aa" stroke-width="2.5" vector-effect="non-scaling-stroke"/>
  </svg><p>${esc(view.image)}</p>`;
  $("#viewCaption").innerHTML = `<p><b>Image</b> ${esc(view.image)}</p><p><b>${reviewed ? "Evidence" : "Report"}</b> ${reviewed ? esc(view.note) : "Recorded findings unavailable for this view."}</p>`;
  $("#viewEvidence").innerHTML = reviewed ? `
    <div class="toolbar"><h2>${view.kind}</h2>${badge(view.source,"blue")}</div>
    <dl>${view.facts.map(([name,value]) => `<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
    <p>${esc(view.takeaway)}</p>
    <div class="related"><small>View evidence</small>${view.ids.map(id => evidenceLink(id)).join("")}</div>`
    : empty("Open Findings & citations to inspect the current run.");
}

function highlights() {
  $("#highlights").hidden = !recorded();
  if (!recorded()) return;
  const full = data.runs.full_context;
  $("#auditSummary").textContent = `Savant reported ${full.findings.length} findings with the full design. Only that run caught the battery size mismatch and linked the hub screws to NASA’s torque rule. Select a system to inspect the evidence.`;
  $("#viewIndex").innerHTML = views.slice(1).map((v,i) =>
    `<button data-view="${i+1}"><b>${v.label}</b><span>${v.summary}</span><span aria-hidden="true">↗</span></button>`).join("");
  const mounts = full.grounding_proposals ?? [], joints = full.missing_joints ?? [];
  const proposals = mounts.length || joints.length ? `<details><summary><b>Savant proposed ${mounts.length} fixed attachments and ${joints.length} missing joints</b></summary>
    <div class="suggestions"><p>These changes still need engineering review and testing.</p>
    <p><b>Attach to the chassis</b> ${mounts.map(m => esc(m.occurrence_name)).join(", ")}.</p>
    <p><b>Model the missing motion</b> ${joints.map(j => esc(j.subsystem) + (j.kind === "prismatic" ? " (slide)" : " (pivot)")).join(", ")}.</p></div></details>` : "";
  const excerptFindings = [
    ["F12","Motor hole spacing off by 1.10 mm"], ["F8","Bolt holes near the edge"],
    ["F11","1.4 mm cooler gap"], ["F6","Tool interference"], ["F7","Arm joint checks"],
    ["F13","Shock mount"], ["F10","Missing battery data"], ["F14","Missing torque data"],
    ["F15","Dimensions that matched"]
  ];
  const extra = `<details><summary><b>What the excerpt run caught separately</b></summary>
      <div class="suggestions">
        <p>With excerpts, Savant also flagged a motor mounting mismatch and a possible gap under the computer’s cooler. Select a finding to check the source and its limitations.</p>
        <div class="related">${excerptFindings.map(id => evidenceLink(id,"rag_baseline")).join("")}</div>
      </div></details>`;
  $("#moreChecks").innerHTML = proposals + extra;
}

function showView(index) {
  currentView = index;
  $("#viewTitle").textContent = views[index].title;
  $("#flange").hidden = index !== 0;
  $("#modes").hidden = index !== 0;
  $("#still").hidden = index === 0;
  renderView();
  selected("#gallery", b => Number(b.dataset.index) === index);
}

$("#gallery").innerHTML = views.map(({file,label,title}, i) =>
  `<button data-index="${i}" title="${esc(title)}" aria-label="${label}"><img width="80" height="52" src="../assets/views/${file}.png" alt=""><span>${label}</span></button>`).join("");
$("#gallery").onclick = e => {
  const button = e.target.closest("button");
  if (!button) return;
  showView(Number(button.dataset.index));
  if (!document.body.classList.contains("enlarged")
    && $("#motion h2").getBoundingClientRect().top < $("header").getBoundingClientRect().bottom
    && $("#gallery").getBoundingClientRect().bottom - $("#motion").getBoundingClientRect().top < innerHeight - $("header").offsetHeight - 16) {
    $("#motion").scrollIntoView();
  }
};
$("#viewIndex").onclick = e => {
  const button = e.target.closest("[data-view]");
  if (!button) return;
  showView(Number(button.dataset.view));
  $("#gallery [aria-pressed=true]").focus({preventScroll:true});
  $("#motion").scrollIntoView();
};
$("#moreChecks").onclick = $("#viewEvidence").onclick = e => {
  const button = e.target.closest("[data-finding]");
  if (!button) return;
  runKey = button.dataset.run;
  $("#filters button").click();
  const detail = [...$("#inspector").children].find(el => el.dataset.id === button.dataset.finding);
  if (!detail) return;
  detail.open = true;
  detail.querySelector("summary").focus({preventScroll:true});
  detail.scrollIntoView();
};
showView(0);
$("#inspectWheel").onclick = () => {
  showView(0);
  split(50);
  $("#angleLabel").value = "30";
  $("#angleLabel").dispatchEvent(new Event("change"));
};

function split(pct) {
  $("#reveal").value = pct;
  $("#flange").style.setProperty("--split", pct + "%");
  $("#divider").hidden = pct === 0 || pct === 100;
  $(".plate.left").hidden = pct < 22;
  $(".plate.right").hidden = pct > 72;
  selected("#modes", b => Number(b.dataset.value) === (pct > 0 && pct < 100 ? 50 : pct));
}
$("#reveal").oninput = e => split(Number(e.target.value));
$("#modes").onclick = e => {
  if (e.target.matches("button")) split(Number(e.target.dataset.value));
};
function enlarge(open) {
  document.body.classList.toggle("enlarged", open);
  if (currentView) renderView();
  $("#expand").setAttribute("aria-pressed", open);
  $("#expand").title = open ? "Exit enlarged view (Esc)" : "Enlarge CAD view";
  if (currentView) renderView();
  $("#expand").setAttribute("aria-label", $("#expand").title);
  document.querySelectorAll(".skip,header,main > :not(.hero),.sweep").forEach(el => el.inert = open);
  $("#expand").focus({preventScroll:true});
}
$("#expand").onclick = () => enlarge(!document.body.classList.contains("enlarged"));
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && document.body.classList.contains("enlarged")) enlarge(false);
});

function telemetry(run) {
  const limit = 4194304;
  const current = run.status === "completed" ? run : {};
  const pct = Math.min(100, (current.prompt_tokens || 0) / limit * 100);
  const cacheShare = current.prompt_tokens && Number.isFinite(current.cached_tokens)
    ? num(100 * current.cached_tokens / current.prompt_tokens, 3) + "%" : "—";
  const cost = Number.isFinite(current.est_cost_usd) ? "$" + num(current.est_cost_usd, 4) : "—";
  const status = run.status === "error" ? badge("Savant run failed", "red")
    : run.status === "completed" ? "" : badge("Pending live Savant run", "amber");
  $("#telemetry").innerHTML = `
    <div class="model">
      <b>${esc(run.model || "subq-savant-1.4")}</b>
      ${status || `<span><i></i>Completed in ${num(current.elapsed_s)} s</span>`}
    </div>
    <div class="context">
      <div><span>4M context</span><span>${num(current.prompt_tokens)} <em>/ ${num(limit)}</em></span></div>
      <div class="meter"><i style="width:${pct}%"></i></div>
      <div><span>${cacheShare} cached</span><span>Est. audit cost ${cost}</span></div>
    </div>`;
}

// Reference values are from the original Rover-v7 sweep and supplied patch.
function chart() {
  const original = data.baseline_cad?.wheels?.[0];
  const patch = data.patched_cad?.wheels?.find(w => w.joint === original?.joint);
  const angles = [0, 15, 30, 60, 120];
  const series = (wheel, reference) => wheel?.sweep?.length
    ? angles.map(a => wheel.sweep.find(s => s.angle_deg === a)?.bolt_x_flange_total_mm3)
    : reference;
  const before = series(original, [25.9182, 83.8575, 84.8229, 84.8229, 25.9182]);
  const after = series(patch, angles.map(() => 25.918));
  const ceiling = Math.max(100, Math.ceil(Math.max(...before.concat(after).filter(Number.isFinite)) / 20) * 20);
  const x = i => 36 + angles[i] * 3.4;
  const y = v => 178 - v * 160 / ceiling;
  const line = (values, color, name) => {
    const points = values.map((v,i) => Number.isFinite(v) ? [x(i), y(v)] : null).filter(Boolean);
    const path = points.map(p => p.join(",")).join(" ");
    return `<g class="${color}">
      ${color === "red" && points.length ? `<polygon fill="url(#shade)" points="${points[0][0]},178 ${path} ${points.at(-1)[0]},178"/>` : ""}
      <polyline stroke="currentColor" stroke-width="2.6" fill="none" points="${path}" ${color === "green" ? 'stroke-dasharray="6 4"' : ""}/>
      ${values.map((v,i) => !Number.isFinite(v) ? "" : `<circle cx="${x(i)}" cy="${y(v)}" r="${color === "red" ? 5 : 3}" fill="var(--panel)" stroke="currentColor" stroke-width="2.4">
        <title>${name} · ${angle(angles[i])} · ${num(v,4)} mm³</title></circle>`).join("")}
    </g>`;
  };
  const readout = (name, values, tone, reference, i) => `
    <div class="${tone}"><small>${name}${reference ? " · Reference" : ""}</small>
    <div><b>${volume(values[i])}</b> <em>mm³</em></div>
    <span title="Change from rest">Δ ${delta((values[i] ?? NaN) - (values[0] ?? NaN))}</span></div>`;
  const trap = Number.isFinite(before[4]) && Number.isFinite(before[0]) && Math.abs(before[4] - before[0]) <= .1 && Math.max(...before.filter(Number.isFinite)) > before[0] + .1;
  $("#chart").innerHTML = `
    <div class="values" aria-live="polite"></div>
    <svg viewBox="0 0 470 210" role="img" aria-label="Wheel bolt and hub flange overlap by angle in cubic millimeters. Select a wheel angle above to inspect values.">
      <defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".13"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
      ${[0,1,2,3,4].map(i => `<path d="M36 ${178-i*40}h408"/><text x="27" y="${182-i*40}" text-anchor="end">${ceiling*i/4}</text>`).join("")}
      ${angles.map((a,i) => `<text x="${x(i)}" y="200" text-anchor="middle">${angle(a)}</text>`).join("")}
      <path id="guide" stroke-dasharray="3 3"/>
      ${line(before,"red","Original")}${line(after,"green","Patched")}
      ${trap ? `<circle cx="444" cy="${y(before[4])}" r="10" fill="none" stroke="var(--amber)" stroke-width="1.5"/>` : ""}
      ${angles.map((a,i) => {
        const start = i === 0 ? 18 : (x(i-1)+x(i))/2;
        const end = i === angles.length-1 ? 465 : (x(i)+x(i+1))/2;
        return `<rect data-step="${i}" x="${start}" width="${end-start}" height="210" fill="transparent"><title>${angle(a)} · Original ${volume(before[i])} mm³ · Patched ${volume(after[i])} mm³</title></rect>`;
      }).join("")}
    </svg>
    <div class="trap">${trap ? `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m12 3 10 17H2ZM12 9v5m0 3v.1"/></svg>
      <div><b>False pass at 120°</b><p>The three bolts line up with the next set of holes. Overlap returns to ${volume(before[4])}&nbsp;mm³, hiding the interference mid-turn.</p></div>` : "Compare intermediate angles with the rest position to detect motion interference."}</div>`;
  const picker = $("#angleLabel");
  picker.innerHTML = angles.map(a => `<option value="${a}">${angle(a)}</option>`).join("");
  function inspect(i) {
    picker.value = angles[i];
    $("#guide").setAttribute("d", `M${x(i)} 12v166`);
    $("#chart .values").innerHTML = readout("Original",before,"red",!original?.sweep?.length,i)
      + readout(patch?.sweep?.length ? "Savant fix" : "Patched",after,"green",!patch?.sweep?.length,i);
    $("#chart").querySelectorAll("text[text-anchor=middle]").forEach((t,j) => t.classList.toggle("current", j === i));
  }
  picker.onchange = () => inspect(picker.selectedIndex);
  $("#chart > svg").onclick = event => {
    if (event.target.hasAttribute("data-step")) inspect(Number(event.target.dataset.step));
  };
  inspect(2);
}

function wheelChanges(samples) {
  const initial = samples[0]?.bolt_x_flange_pairs;
  if (!initial) return [];
  const changes = new Map();
  for (const sample of samples.slice(1)) {
    const pairs = sample.bolt_x_flange_pairs;
    if (!pairs) continue;
    for (const pair of new Set([...Object.keys(initial), ...Object.keys(pairs)])) {
      const v0 = initial[pair] ?? 0, v1 = pairs[pair] ?? 0;
      const diff = Math.abs(v1 - v0);
      if (diff > Math.max(.1, Math.abs(changes.get(pair)?.delta_mm3 ?? 0))) {
        changes.set(pair, {pair, v0_mm3:v0, v1_mm3:v1, delta_mm3:v1-v0, angle:sample.angle_deg});
      }
    }
  }
  return [...changes.values()];
}

function jointInfo(joint) {
  const wheel = joint.station != null || !!joint.sweep;
  const samples = joint.sweep ?? joint.samples ?? [];
  const tests = samples.filter(s => s.angle_deg !== 0);
  const sample = tests.find(s => s.drive?.moved === false) ?? tests.find(s => s.angle_deg === 30) ?? tests.at(-1);
  const drive = sample?.drive ?? {};
  const moved = joint.status === "failed_drive" ? false : drive.moved;
  const complete = tests.length > 0 && samples.every(s => (wheel ? s.bolt_x_flange_complete : s.complete) === true);
  const changed = wheel ? wheelChanges(samples) : joint.changed_pairs ?? [];
  const rest = wheel ? joint.bolt_x_flange_0deg_mm3 : samples[0]?.total_mm3;
  const max = wheel ? joint.bolt_x_flange_max_mm3 : Math.max(...samples.map(s => s.total_mm3));
  const issue = wheel ? joint.has_motion_inconsistency : joint.status === "changing_interference";
  const verified = complete && typeof moved === "boolean";
  const status = moved === false ? badge("No motion", "red") : !verified ? badge("Unverified", "amber")
    : issue ? wheel ? badge("Interference", "red") : badge("Overlap change", "amber") : badge("No delta", "green");
  return {joint, wheel, samples, moved, verified, issue, rest, max, status, changed,
    count: joint.changed_pair_count ?? (samples.length ? changed.length : null),
    requested: drive.requested_deg ?? sample?.angle_deg, actual: drive.actual_deg};
}
const joints = cad => [...(cad?.wheels ?? []), ...(cad?.non_wheel_joints ?? [])].map(jointInfo);
const driveBadge = moved => moved === true ? badge("Moved","green") : moved === false ? badge("Failed drive","red") : "—";

function jointDetail(row, label) {
  const pairs = row.changed.map(c => `<li><code>${esc(c.pair)}</code><span>${angle(c.angle ?? row.requested)} · ${num(c.v0_mm3,4)} → ${num(c.v1_mm3,4)} &nbsp; Δ ${delta(c.delta_mm3,4)} mm³</span></li>`).join("");
  return `<div class="detail"><b>${label} · ${row.wheel ? "Bolt × flange" : esc(row.joint.child) + " × " + esc(row.joint.parent)}</b>
    <p>${row.samples.map(s => angle(s.angle_deg) + " / " + num(s.bolt_x_flange_total_mm3 ?? s.total_mm3,4) + " mm³").join(" &nbsp; · &nbsp; ") || "No samples recorded."}</p>
    ${pairs ? `<ul>${pairs}</ul>` : row.moved === false ? "Drive failed. No motion comparison available." : "No changed pairs reported."}</div>`;
}

function matrix() {
  const all = joints(data.baseline_cad);
  const patched = new Map(joints(data.patched_cad).map(row => [row.joint.joint, row]));
  const visible = all.filter(row => ({
    All:true, "Failed Drive":row.moved === false, "Verified CAD":row.verified,
    "Needs Review":row.issue || !row.verified || row.moved === false, Unverified:!row.verified
  })[filter]);
  $("#jointCount").textContent = visible.length === all.length ? all.length : visible.length + " / " + all.length;
  $("#summary").innerHTML = visible.length ? `<span class="red">${visible.filter(r => r.moved === false).length} failed drives</span>
    <span class="amber">${visible.filter(r => r.issue).length} overlap changes</span>
    <span class="green">${visible.filter(r => r.moved && !r.issue && r.verified).length} stable</span>` : "";
  if (!visible.length) {
    $("#matrix").innerHTML = !all.length ? empty("Waiting for the baseline motion report.")
      : filter === "Spec Citation" ? '<p class="empty">PDF citations are in the <a href="#findings">findings inspector ↓</a></p>'
      : empty("No joints match this filter.");
    return;
  }
  const heads = ["Joint", "Drive", "Requested", "Actual", "Rest mm³", "Max mm³", "120° mm³", "Δ pairs", "Status"];
  if (patched.size) heads.push("Patched max mm³");
  const rows = visible.map((row, i) => {
    const patch = patched.get(row.joint.joint);
    const cells = r => `<td>${driveBadge(r.moved)}</td><td>${angle(r.requested)}</td><td>${angle(r.actual)}</td>
      <td>${volume(r.rest)}</td><td class="${r.issue ? "red" : ""}">${volume(r.max)}</td>
      <td>${volume(r.joint.bolt_x_flange_120deg_mm3)}</td><td>${num(r.count)}</td><td>${r.status}</td>`;
    return `<tr class="joint"><td><button aria-expanded="false" aria-controls="detail-${i}">${esc(row.joint.joint)}</button></td>
      ${cells(row)}${patched.size ? `<td>${volume(patch?.max)}</td>` : ""}</tr>
      <tr hidden id="detail-${i}"><td colspan="${heads.length}">
      ${jointDetail(row,"Original")}
      ${patch ? `<div class="patch">${table(heads.slice(0,-1),`<tr><td>Patched</td>${cells(patch)}</tr>`)}${jointDetail(patch,"Patched")}</div>` : ""}
      </td></tr>`;
  }).join("");
  const wheelNote = visible.some(row => row.wheel)
    ? "Wheel rows show the 30° drive and the largest change per bolt–plate pair across the sweep. " : "";
  $("#matrix").innerHTML = table(heads,rows) + `<p class="note">${wheelNote}A dash means the measurement was unavailable or did not apply.</p>`;
}
$("#matrix").onclick = e => {
  const tr = e.target.closest(".joint");
  if (!tr) return;
  const detail = tr.nextElementSibling;
  detail.hidden = !detail.hidden;
  tr.querySelector("button").setAttribute("aria-expanded", !detail.hidden);
};

function scoreboard() {
  const runs = [data.runs?.rag_baseline ?? {}, data.runs?.full_context ?? {}];
  const labels = ["Excerpts (RAG)", "Full-context Savant"];
  const completed = r => r.status === "completed";
  const metrics = (r) => [
    ["Prompt tokens", r => r.prompt_tokens], ["Cached tokens", r => r.cached_tokens],
    ["Elapsed", r => r.elapsed_s, n => num(n) + " s"],
    ["Est. cost", r => r.est_cost_usd, n => "$" + num(n,4)],
    ["Wheels identified", r => r.cad_score?.wheels_found, n => n + " / 6", 6],
    ["Failed drives found", r => r.cad_score?.failed_drives_found, n => n + " / 4", 4],
    ["Citations verified", r => r.citation_score?.verified, (n,r) => n + " / " + num(r.citation_score.total), r.citation_score?.total ?? 0]
  ];
  $("#scores").innerHTML = runs.map((r,index) => {
    const live = completed(r);
    const cad = r.cad_score ?? {}, cit = r.citation_score ?? {};
    const bars = metrics(r).map(([label,get,format = n => num(n),limit]) => {
      const max = limit ?? Math.max(...runs.map(run => completed(run) ? get(run) ?? 0 : 0));
      const n = live ? get(r) : null;
      const width = max && Number.isFinite(n) ? Math.min(100, n / max * 100) : 0;
      return `<div class="bar">${label}<svg viewBox="0 0 100 5" preserveAspectRatio="none" aria-hidden="true"><rect width="${width}" height="5"/></svg>
        <b>${Number.isFinite(n) ? format(n,r) : "—"}</b></div>`;
    }).join("");
    return `<article><h3>${labels[index]}${badge(r.status || "pending",live ? "green" : r.status === "error" ? "red" : "amber")}</h3>${bars}
      ${live ? `<p>Solar ${check(cad.solar_found)} · Boss overlap ${check(cad.boss_overlap_handled)} · ${num(cad.false_positives)} false positives</p>
        <p>${num(cit.wrong_page)} wrong page · ${num(cit.unverified)} unverified citations</p>` : ""}</article>`;
  }).join("");
  const checks = new Map([
    ["Wheel bolt–flange motion interpenetration (all 6)", "Identified the bolt fault on all six wheels"],
    ["Solar wing actuator detachment (both wings)", "Identified both solar wings pulling away from their supports"],
    ["4 silent failed articulation drives (moved=false)", "Found all four joints that failed to move"],
    ["25D output boss persistent overlap handled properly", "Recognized the constant overlap around the motor shaft"],
    ["Executable body_transfer repair patch (0 false positives)", "Produced the full 24-edit drivetrain repair"],
    ["Verbatim verified PDF spec citations (≥1)", "Provided at least one verified citation"]
  ]);
  const rows = (data.comparison_matrix ?? []).map(item => `<tr><td>${esc(checks.get(item.check) ?? item.check)}</td>
    <td>${check(item.static_only)}</td><td>${check(completed(runs[0]) ? item.rag : null)}</td>
    <td>${check(completed(runs[1]) ? item.full_context : null)}</td></tr>`).join("");
  $("#comparison").innerHTML = rows ? table(["Check","Static model",...labels],rows) : empty("No comparison results yet.");
}

const statuses = new Map([
  ["verified_exact_page", ["Verified exact page","green"]],
  ["verified_high_overlap", ["High overlap","blue"]],
  ["found_different_page", ["Wrong page","red"]],
  ["unverified_visual_page", ["Visual page","amber"]],
  ["unverified_not_found", ["Not found","red"]],
  ["too_short_or_incomplete", ["Incomplete","amber"]]
]);
function pdfLink(file, name, page) {
  if (!file || !/^[^/\\]+\.pdf$/i.test(file)) return esc(name);
  const hash = Number.isInteger(Number(page)) && page > 0 ? "#page=" + Number(page) : "";
  if (data.external_specs) {
    const doc = data.specs_manifest?.documents?.find(d => d.filename === file);
    if (!doc?.url?.startsWith("https://")) return esc(name);
    return `<a href="${esc(doc.url)}${hash}" target="_blank" rel="noopener noreferrer">${esc(name)} ↗</a>`;
  }
  return `<a href="../specs/${encodeURIComponent(file)}${hash}" target="_blank" rel="noopener">${esc(name)} ↗</a>`;
}
function citation(c) {
  const link = pdfLink(c.doc, c.doc + " · p. " + (c.page ?? "—"), c.page);
  return `<blockquote>${badge(...(statuses.get(c.status) ?? ["Unverified","amber"]))} ${link}
    ${c.actual_page ? " · " + pdfLink(c.doc,"Found on p. " + c.actual_page,c.actual_page) : ""}
    <p>${esc(c.quote)}</p></blockquote>`;
}

function inspector() {
  const run = data.runs?.[runKey] ?? {};
  const findings = run.findings ?? [];
  const visible = findings.filter(f => {
    const citations = f.citations ?? [];
    const unverified = citations.some(c => !["verified_exact_page","verified_high_overlap"].includes(c.status))
      || (f.category === "spec_mismatch" && !citations.length);
    return ({
      All:true, "Verified CAD":f.cad_verified === true, "Spec Citation":citations.length > 0,
      "Failed Drive":f.category === "failed_drive", Unverified:unverified,
      "Needs Review":unverified || f.category === "needs_review" || !!f.uncertainty
    })[filter];
  });
  $("#findingCount").textContent = visible.length;
  $("#matching").textContent = visible.length + (visible.length === 1 ? " matching finding" : " matching findings");
  $("#matching").hidden = filter === "All";
  $("#clearFilter").hidden = filter === "All";
  $("#clearFilter").textContent = filter + " ×";
  selected("#runChoice", b => b.dataset.run === runKey);
  const field = (label, value) => `<div><small>${label}</small><p>${esc(value || "—")}</p></div>`;
  $("#inspector").innerHTML = visible.map(f => {
    const tone = ["critical","high"].includes(f.severity) ? "red" : f.severity === "medium" ? "amber" : "blue";
    const citations = f.citations ?? [];
    const codes = new Set(citations.map(c => c.status));
    return `<details data-id="${esc(f.id)}"><summary><code>${esc(f.id)}</code>${badge(f.severity,tone)}<b>${esc(f.title)}</b>
      ${f.cad_verified === true ? badge("Verified CAD","green") : ""}
      ${[...codes].map(s => badge(...(statuses.get(s) ?? ["Unverified","amber"]))).join("")}</summary>
      <div class="evidence">
        ${field("Category", f.category?.replaceAll("_"," "))}
        ${field("Feature IDs",f.feature_ids?.join(", "))}${field("Affected bodies",f.bodies?.join(" · "))}
        ${field("CAD evidence",f.evidence)}
        ${citations.map(citation).join("")}
        ${field("Proposed repair",f.repair)}${field("Uncertainty",f.uncertainty)}
      </div></details>`;
  }).join("") || empty(run.status === "error" ? "Run failed. No findings available."
    : run.status !== "completed" ? "Waiting for " + (runKey === "full_context" ? "Full-Context Savant" : "RAG Baseline") + " results."
    : filter === "Verified CAD" ? "No findings marked as CAD verified. See the joint matrix for measured results."
    : findings.length ? "No findings match this filter." : "No findings reported.");
}
$("#runChoice").onclick = e => {
  if (!e.target.matches("button")) return;
  runKey = e.target.dataset.run;
  inspector();
};
$("#clearFilter").onclick = () => {
  $("#filters button").click();
  $("#findings").scrollIntoView();
  $("#runChoice button[aria-pressed=true]").focus({preventScroll:true});
};
$("#filters").onclick = e => {
  if (!e.target.matches("button")) return;
  filter = e.target.textContent;
  selected("#filters", b => b.textContent === filter);
  matrix();
  inspector();
  markSection();
};

function library() {
  const manifest = data.specs_manifest ?? {};
  const docs = manifest.documents ?? [];
  const pages = manifest.total_pages ?? docs.reduce((n,d) => n+d.pages,0);
  const evaluation = data.baseline_cad?.eval;
  $("#subtitle").textContent = `${num(evaluation?.bodies_total ?? 1395)} solids  ·  ${num(evaluation?.timeline_errors ?? 0)} CAD errors  ·  ${docs.length || 12} specs  ·  ${pages || 415} pages`;
  $("#docCount").textContent = docs.length ? `${docs.length} PDFs · ${num(pages)} pages · ${num(manifest.total_bytes/1e6,2)} MB` : "";
  const rows = docs.map(d => `<tr><td>${pdfLink(d.filename,d.title)}</td><td>${num(d.pages)}</td><td>${num(d.bytes/1e6,2)}</td>
    <td>${esc(d.subsystem_scope)}</td><td>${d.license === "public_domain" ? badge("Public Domain","green") : badge("Fetch Script","blue")}</td></tr>`).join("");
  $("#library").innerHTML = rows ? table(["Document","Pages","MB","Subsystem scope","License"],rows) : empty("Spec manifest unavailable.");
}

async function read(path) {
  try {
    const response = await fetch(path, {cache:"no-store"});
    if (response.ok) return await response.json();
  } catch { /* Try the next local source. */ }
  return null;
}
async function load() {
  $("#reload").disabled = true;
  const next = await read("/api/data") ?? await read("../runs/dashboard_data.json");
  data = next ?? {};
  if (!data.specs_manifest?.documents) data.specs_manifest = await read("../specs/manifest.json");
  if (!next) {
    data.baseline_cad = await read("../runs/baseline_motion_report.json");
    data.patched_cad = await read("../runs/patched_motion_report.json");
  }
  if (!data.runs?.full_context && data.runs?.rag_baseline?.findings?.length) runKey = "rag_baseline";
  $("#notice").hidden = !!next;
  $("#notice").textContent = "Dashboard data unavailable. Showing local files and reference values. Use Reload reports to try again.";
  overview();
  renderView();
  highlights();
  telemetry(data.runs?.full_context ?? {});
  chart();
  matrix();
  scoreboard();
  inspector();
  library();
  markSection();
  $("#reload").disabled = false;
}
$("#reload").onclick = load;
load();
