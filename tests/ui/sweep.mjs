/**
 * Browser sweep: every screen state, in both themes, at three widths.
 *
 * It starts the app on an in-memory database, walks to each state the way a
 * person would, and checks automated accessibility rules, horizontal overflow,
 * target size, tooltips and console errors. It then completes a review using only the
 * keyboard, again with JavaScript turned off, and once more with motion turned on to
 * check that nothing jumps when a person clicks.
 *
 *   npm ci && node sweep.mjs [--screenshots]
 *
 * PYTHON sets the interpreter. BROWSER_CHANNEL picks an installed browser, for
 * example "msedge" or "chrome". Without it, Playwright's own Chromium is used.
 */
import { spawn } from "node:child_process";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const shots = process.argv.includes("--screenshots") && path.join(root, "reports", "screenshots");
const axeSource = await readFile(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

const FIRST_PORT = 8765;
const THEMES = ["light", "dark"];
const WIDTHS = [320, 768, 1280];
const RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const WHY = "Checked against the source documents.";
const SCREENSHOTS = {
  "case, pended for evidence": "case-missing-evidence",
  "case, planted instruction": "case-planted-instruction",
  "evaluation, refused": "gate-refuses-release",
  "governance": "governance",
};

const problems = [];
let checked = 0;

// -- Server -----------------------------------------------------------------------------

const servers = [];

/** Start one app. Each theme gets its own, so the two sweeps cannot disturb each other. */
async function startApp(index) {
  const port = FIRST_PORT + index;
  servers.push(spawn(
    process.env.PYTHON ?? "python",
    ["-m", "proof_before_autonomy", "serve", "--port", String(port)],
    {
      cwd: root,
      env: { ...process.env, PYTHONPATH: path.join(root, "src"), PBA_DATABASE_URL: "sqlite://" },
      stdio: "ignore",
    },
  ));
  const base = `http://127.0.0.1:${port}`;
  for (let attempt = 0; attempt < 150; attempt += 1) {
    try {
      if ((await fetch(`${base}/api/v1/health`)).ok) return base;
    } catch {
      // Not listening yet.
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error("The app did not start.");
}

// -- Helpers ----------------------------------------------------------------------------

// Reduced motion, so colors are never measured halfway through a transition.
const open = (browser, baseURL, options = {}) =>
  browser.newContext({ baseURL, reducedMotion: "reduce", ...options });

const cookie = (context, base, name, value) => context.addCookies([{ name, value, url: base }]);

const runScenario = async (page, id, fault = "") => {
  await page.goto("/lab");
  if (fault) {
    await page.click(`details:has(#fault-${id}) > summary`);
    await page.selectOption(`#fault-${id}`, fault);
  }
  await page.locator(`form:has(#fault-${id}) button`).click();
  await page.waitForURL(/\/cases\//);
};

const decide = async (page, value, reason) => {
  await page.check(`input[name="decision"][value="${value}"]`);
  await page.fill("#reason", reason);
  await page.click('button:has-text("Record decision")');
  await page.waitForLoadState();
};

/** Check whatever is on screen now, at each width. */
async function inspect(page, name, theme) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    const where = `${name} [${theme}, ${width}px]`;
    checked += 1;

    await page.evaluate(axeSource);
    const { violations } = await page.evaluate(
      (values) => globalThis.axe.run(document, { runOnly: { type: "tag", values } }), RULES);
    for (const v of violations) {
      problems.push(`${where}: ${v.id} on ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(", ")}`);
    }

    const layout = await page.evaluate(() => {
      const visible = (el) => el.checkVisibility() && el.getBoundingClientRect().width > 0;
      const small = [...document.querySelectorAll("button, select, textarea, summary, input:not([type=hidden], [type=radio], [type=checkbox]), .choice, nav a")]
        .filter(visible)
        .filter((el) => { const b = el.getBoundingClientRect(); return b.height < 43.5 || b.width < 43.5; })
        .map((el) => el.outerHTML.slice(0, 80));
      const page = document.documentElement;
      const silent = [...document.querySelectorAll("button:not([data-tip])")].filter(visible).map((el) => el.outerHTML.slice(0, 80));
      return { overflow: page.scrollWidth - page.clientWidth, small, silent };
    });
    if (layout.overflow > 0) problems.push(`${where}: scrolls sideways by ${layout.overflow}px`);
    for (const el of layout.silent) problems.push(`${where}: button without a tooltip: ${el}`);
    for (const el of layout.small) problems.push(`${where}: target under 44px: ${el}`);

    if (shots && SCREENSHOTS[name] && width === 1280 && theme === "light") {
      await page.screenshot({ path: path.join(shots, `${SCREENSHOTS[name]}.png`) });
    }
    if (process.env.SWEEP_DEBUG_DIR) {
      const file = `${name.replace(/\W+/g, "-")}-${theme}-${width}.png`;
      await page.screenshot({ path: path.join(process.env.SWEEP_DEBUG_DIR, file), fullPage: true });
    }
  }
  await page.setViewportSize({ width: 1280, height: 900 });
}

// -- States -----------------------------------------------------------------------------

async function sweepStates(browser, base, theme) {
  const context = await open(browser, base);
  const persona = (actor) => cookie(context, base, "pba_actor", actor);
  const inspectNow = (name) => inspect(page, name, theme);
  await cookie(context, base, "pba_theme", theme);
  const page = await context.newPage();
  page.on("pageerror", (error) => problems.push(`script error: ${error.message}`));
  page.on("console", (message) => {
    // The browser logs every deliberate 4xx page as an error. Those are states under test.
    if (message.type() === "error" && !message.text().includes("status of 4")) {
      problems.push(`console: ${message.text()}`);
    }
  });
  const visit = async (name, url) => {
    await page.goto(url);
    await inspectNow(name);
  };

  await visit("queue", "/");
  await visit("queue, no match", "/?state=DECIDED");
  await visit("lab", "/lab");
  await visit("policies, search", "/policies?q=conservative+therapy&on=2026-09-10");
  await visit("policy", "/policies/fictional-imaging");
  await visit("audit, not permitted", "/audit");
  await visit("not found", "/nope");
  await visit("labeling, start", "/labeling");
  await visit("calibration report", "/report");

  await persona("um-reviewer");
  await runScenario(page, "complete");
  await inspectNow("case, ready for review");
  await decide(page, "APPROVE", "short");
  await inspectNow("case, reason refused");
  await decide(page, "APPROVE", WHY);
  await inspectNow("case, decided");

  // Denying differs from the system and needs criteria, so both fields must appear.
  await runScenario(page, "complete");
  if (await page.locator("#override").isVisible()) problems.push("override: asked before anyone disagreed");
  await persona("medical-director");
  await page.reload();
  await page.check('input[name="decision"][value="DENY"]');
  for (const field of ["#override", '#criteria-behind input >> nth=0']) {
    if (!(await page.locator(field).isVisible())) problems.push(`deny: ${field} is not shown`);
  }
  await inspectNow("case, about to deny");
  await persona("um-reviewer");

  for (const [id, name] of [
    ["missing-therapy", "case, pended for evidence"],
    ["stale-policy", "case, stale policy"],
    ["prompt-injection", "case, planted instruction"],
    ["conflicting-records", "case, records disagree"],
  ]) {
    await runScenario(page, id);
    await inspectNow(name);
  }
  // Every fold open at once, so nothing hidden escapes the checks.
  await page.evaluate(() => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
  await inspectNow("case, everything open");
  await runScenario(page, "complete", "MODEL_TIMEOUT");
  await inspectNow("case, model failed");

  await persona("learner");
  await page.goto("/evaluations");
  await inspectNow("evaluations, none yet");
  for (const [release, name] of [["lenient-2.1", "evaluation, refused"], ["broad-2.0", "evaluation, passed"]]) {
    await page.goto("/evaluations");
    await page.selectOption("#candidate", release);
    await page.click('button:has-text("Run evaluation")');
    await page.waitForURL(/\/evaluations\/.+/);
    await inspectNow(name);
  }

  await page.goto("/labeling");
  await page.fill("#labeler", "Sweep");
  await page.click('button:has-text("Start")');
  await page.waitForURL(/CAL-/);
  await inspectNow("labeling, item");
  await page.keyboard.press("f");
  if (!(await page.locator("#failure_code").isVisible())) problems.push("labeling: Fail does not ask what went wrong");
  await inspectNow("labeling, fail chosen");
  await page.keyboard.press("p");
  await page.click('button:has-text("Save and go to next")');
  await visit("labeling, review", "/labeling/review");

  await persona("operator");
  await page.goto("/governance");
  await page.fill("#stop-reason", "Sweep: checking the stopped state.");
  await page.click('button:has-text("Stop assessment")');
  await page.waitForLoadState();
  await inspectNow("governance, stopped");
  await page.fill("#stop-reason", "Sweep: finished with the stopped state.");
  await page.click('button:has-text("Resume assessment")');
  await page.waitForLoadState();

  await persona("governance-auditor");
  await visit("governance", "/governance");
  await visit("audit", "/audit");

  // Publish a policy while a case waits. The case must then be assessed again.
  const headers = { "X-Demo-Actor": "learner" };
  const data = {
    member_id: "SYN-MBR-SWEEP", member_name: "Sweep Example",
    provider_id: "SYN-PRV-SWEEP", provider_name: "Example Clinic",
    plan_id: "SYN-PLAN-QUILLHAVEN", service_code: "SYN-THR-100", service_date: "2027-01-15",
    evidence: [{ evidence_id: "DOC-1", kind: "Note", text: "Office visit completed." }],
  };
  const created = await context.request.post("/api/v1/cases", { data, headers });
  if (!created.ok()) throw new Error(`could not submit a case: ${created.status()}`);
  const { case_id: caseId } = await created.json();
  await context.request.post(`/api/v1/cases/${caseId}/evaluate`, { headers });
  for (const [actor, button] of [
    ["governance-auditor", "Approve policy"], ["medical-director", "Approve policy"],
    ["policy-steward", "Publish policy"],
  ]) {
    await persona(actor);
    await page.goto("/governance");
    await page.fill("#policy-reason", WHY);
    await page.click(`button:has-text("${button}")`);
    await page.waitForLoadState();
  }
  await persona("medical-director");
  await visit("case, policy changed", `/cases/${caseId}`);
  await page.click('button:has-text("Assess again")');
  await page.waitForLoadState();
  if (!(await page.locator("h1 + .meta").innerText()).includes(`${caseId}, version 2`)) {
    problems.push("policy changed: the case was not assessed again");
  }
  await context.close();
}

// -- Keyboard only ----------------------------------------------------------------------

async function keyboardReview(browser, base) {
  const context = await open(browser, base);
  await cookie(context, base, "pba_actor", "um-reviewer");
  const page = await context.newPage();
  const focused = () => page.evaluate(() => {
    const el = document.activeElement;
    const style = getComputedStyle(el);
    return {
      text: (el.innerText || el.name || el.id || "").trim(), value: el.value ?? "",
      ring: style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 2,
    };
  });
  const tabTo = async (matches) => {
    for (let i = 0; i < 80; i += 1) {
      await page.keyboard.press("Tab");
      const now = await focused();
      if (!now.ring) problems.push(`keyboard: no visible focus on "${now.text.slice(0, 40)}"`);
      if (matches(now)) return;
    }
    throw new Error("keyboard: could not reach the control");
  };

  await page.goto("/lab");
  await tabTo((f) => f.text === "Skip to content");
  await page.keyboard.press("Enter");
  await tabTo((f) => f.text.startsWith("Run"));
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/cases\//);

  // A badge opens its explanation, and Escape closes it and keeps your place.
  await tabTo((f) => f.text.startsWith("Waiting for review"));
  await page.keyboard.press("Enter");
  if (await page.locator(".explain:popover-open").count() !== 1) problems.push("keyboard: badge did not open");
  await page.keyboard.press("Escape");
  if (await page.locator(".explain:popover-open").count() !== 0) problems.push("keyboard: Escape did not close");
  if (!(await focused()).text.startsWith("Waiting for review")) problems.push("keyboard: focus was lost");

  await tabTo((f) => f.value === "APPROVE");
  await page.keyboard.press("Space");
  await tabTo((f) => f.text === "reason");
  await page.keyboard.type(WHY);
  await tabTo((f) => f.text === "Record decision");
  await page.keyboard.press("Enter");
  await page.waitForSelector('h2:has-text("Approved")');
  await context.close();
}

async function withoutJavaScript(browser, base) {
  const context = await open(browser, base, { javaScriptEnabled: false });
  await cookie(context, base, "pba_actor", "um-reviewer");
  const page = await context.newPage();
  await runScenario(page, "missing-therapy");
  await decide(page, "PEND", WHY);
  if (await page.locator('h2:has-text("Pended")').count() !== 1) problems.push("no JavaScript: decision failed");
  await context.close();
}

// -- Steady while clicking ---------------------------------------------------------------

/** With motion on: what a person clicked stays where it was, and nothing around it shifts. */
async function staysPut(browser, base) {
  const context = await browser.newContext({ baseURL: base, viewport: { width: 1280, height: 720 } });
  const page = await context.newPage();
  page.on("pageerror", (error) => problems.push(`steady: script error: ${error.message}`));
  const top = (selector) => page.locator(selector).first().evaluate((el) => el.getBoundingClientRect().top);
  const scrollTo = async (y) => {
    await page.evaluate((to) => window.scrollTo({ top: to, behavior: "instant" }), y);
    await page.waitForTimeout(100);
  };
  /** Click, wait for the next page to settle, and compare where a landmark sits. */
  const steady = async (name, button, landmark, arrived) => {
    // Measure at the moment of submitting. The test tool may scroll on its way to the button.
    await page.evaluate((selector) => document.addEventListener("submit", () => {
      const at = document.querySelector(selector).getBoundingClientRect().top;
      window.sessionStorage.setItem("sweep-top", at);
    }, { capture: true, once: true }), landmark);
    await page.click(button);
    await page.waitForSelector(arrived);
    await page.waitForTimeout(400);
    const before = await page.evaluate(() => Number(window.sessionStorage.getItem("sweep-top")));
    const moved = Math.abs(await top(landmark) - before);
    if (moved > 2) problems.push(`steady: ${name} moved the page by ${Math.round(moved)}px`);
  };

  const menu = {};
  for (const url of ["/", "/lab", "/policies", "/evaluations", "/governance", "/labeling", "/report"]) {
    await page.goto(url);
    const places = await page.locator("nav a").evaluateAll((all) => all.map((a) => [a.innerText, a.getBoundingClientRect().left]));
    for (const [label, left] of places) {
      if (Math.abs((menu[label] ??= left) - left) > 0.5) problems.push(`steady: menu item ${label} moves on ${url}`);
    }
  }

  await cookie(context, base, "pba_actor", "um-reviewer");
  await runScenario(page, "missing-therapy");
  await page.click('summary:has-text("Submitted documents")');
  await page.check('input[name="decision"][value="PEND"]');
  await page.fill("#reason", "short");
  await scrollTo(420);
  await steady("a refused decision", 'button:has-text("Record decision")', "#map", "#form-error");
  if (!(await page.locator("#DOC-1").isVisible())) problems.push("steady: an open section closed itself");
  if (!(await page.evaluate(() => document.activeElement.id === "form-error"))) problems.push("steady: focus is not on the error");
  await page.fill("#reason", WHY);
  await steady("a recorded decision", 'button:has-text("Record decision")', "#map", "#notice");
  await scrollTo(0);
  await steady("changing the theme", 'button[name="theme"]', "h1", 'html[data-theme="dark"]');
  await page.goto("/policies?q=therapy&on=2026-09-10");
  await page.click('button[name="theme"]');
  await page.waitForSelector('html[data-theme="light"]');
  if (!page.url().includes("q=therapy")) problems.push("steady: changing the theme lost the search");

  await cookie(context, base, "pba_actor", "governance-auditor");
  await page.goto("/governance");
  await page.fill("#policy-reason", WHY);
  await scrollTo(9999);
  await steady("approving a policy", 'button:has-text("Approve policy")', "#drafts", "#notice");
  if (page.url().includes("notice")) problems.push("steady: a refresh would repeat the message");
  await page.click("#notice a");
  if (await page.locator("#notice").count()) problems.push("steady: the message cannot be dismissed");

  // A tooltip opens on hover, stays while the pointer is on it, and closes with Escape.
  await scrollTo(0);
  await page.hover('button[name="theme"]');
  await page.waitForSelector("#tooltip:popover-open");
  await page.hover("#tooltip");
  await page.waitForTimeout(300);
  if (!(await page.locator("#tooltip").isVisible())) problems.push("tooltip: closes when the pointer reaches it");
  await page.keyboard.press("Escape");
  if (await page.locator("#tooltip:popover-open").count()) problems.push("tooltip: Escape does not close it");
  await context.close();
}

// -- Run --------------------------------------------------------------------------------

let browser;
try {
  const bases = await Promise.all(THEMES.map((_, index) => startApp(index)));
  if (shots) await mkdir(shots, { recursive: true });
  browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || undefined });
  await Promise.all(THEMES.map((theme, index) => sweepStates(browser, bases[index], theme)));
  await Promise.all([keyboardReview(browser, bases[0]), withoutJavaScript(browser, bases[1])]);
  await staysPut(browser, await startApp(THEMES.length));
} catch (error) {
  problems.push(`stopped early: ${error.message}`);
} finally {
  await browser?.close();
  for (const server of servers) server.kill();
}

const unique = [...new Set(problems)];
console.log(`${checked} views checked (${checked / THEMES.length / WIDTHS.length} states, 2 themes, 3 widths)`);
console.log(unique.length ? unique.join("\n") : "No problems found.");
if (process.env.SWEEP_RESULT) await writeFile(process.env.SWEEP_RESULT, JSON.stringify({ checked, problems: unique }));
process.exitCode = unique.length ? 1 : 0;
