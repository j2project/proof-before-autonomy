/**
 * Browser check of the read-only copy (ADR-0018).
 *
 * It serves the built folder the way GitHub Pages does, under a project path, and opens
 * one page of each kind in both themes and at three widths. It then uses the copy like a
 * visitor: filters the queue, breaks the model in the lab, tests a release, keeps the
 * theme from page to page, and tries again with JavaScript off.
 *
 *   python scripts/build_demo.py && node tests/ui/demo.mjs [folder]
 *
 * BROWSER_CHANNEL picks an installed browser, for example "msedge" or "chrome".
 */
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { check, WIDTHS } from "./check.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const site = path.resolve(process.argv[2] ?? path.join(root, "demo-site"));
const PREFIX = "/proof-before-autonomy/";
const THEMES = ["light", "dark"];
const PAGES = [
  "", "queue/DECIDED/all/", "queue/PENDED/all/", "cases/PA-00001/", "lab/",
  "lab/missing-therapy/none/", "lab/conflicting-records/none/", "lab/complete/MODEL_TIMEOUT/",
  "lab/complete/FABRICATED_QUOTE/", "policies/", "policies/example-search/",
  "policies/fictional-imaging/", "evaluations/", "evaluations/lenient-2.1/",
  "evaluations/broad-2.0/", "governance/", "labeling/", "labeling/review/",
  "labeling/example/", "report/", "audit/", "a/page/that/is/not/here",
];
const TYPES = {
  ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain",
};

const problems = [];
let checked = 0;

/** A static host: folders open their index page, and anything unknown gets 404.html. */
const server = createServer(async (request, response) => {
  const { pathname } = new URL(request.url, "http://host");
  const file = path.join(site, decodeURIComponent(pathname.replace(PREFIX, "/")), pathname.endsWith("/") ? "index.html" : "");
  try {
    if (!pathname.startsWith(PREFIX) || !file.startsWith(site)) throw new Error("outside the site");
    const body = await readFile(file);
    response.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" }).end(body);
  } catch {
    response.writeHead(404, { "Content-Type": TYPES[".html"] }).end(await readFile(path.join(site, "404.html")));
  }
});

async function openPage(browser, base, options = {}) {
  const context = await browser.newContext({ baseURL: base, reducedMotion: "reduce", ...options });
  const page = await context.newPage();
  page.on("pageerror", (error) => problems.push(`script error on ${page.url()}: ${error.message}`));
  page.on("console", (message) => {
    // A missing page is logged as an error. One is opened on purpose.
    const expected = message.text().includes("status of 404") && page.url().endsWith("/not/here");
    if (message.type() === "error" && !expected) problems.push(`console on ${page.url()}: ${message.text()}`);
  });
  page.on("request", (request) => {
    if (!request.url().startsWith(base)) problems.push(`${page.url()} asked another site for ${request.url()}`);
  });
  return page;
}

async function sweep(browser, base, theme, addresses) {
  const page = await openPage(browser, base);
  await page.goto("./");
  if (theme === "dark") await page.click("[data-demo-theme]");
  for (const address of addresses) {
    await page.goto(address || "./");
    if (await page.locator("html").getAttribute("data-theme") !== theme) problems.push(`${address}: the theme was not kept`);
    await page.evaluate(() => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: 900 });
      checked += 1;
      for (const problem of await check(page)) problems.push(`${address || "queue"} [${theme}, ${width}px]: ${problem}`);
    }
  }
  await page.context().close();
}

/** Use the copy the way a visitor would. */
async function visit(browser, base) {
  const page = await openPage(browser, base);
  const expect = async (what, selector) => {
    if (await page.locator(selector).count() < 1) problems.push(`visit: ${what} (${page.url()})`);
  };

  await page.goto("./");
  await page.selectOption("#state", "ESCALATED");
  await page.click('button:has-text("Filter")');
  await page.waitForURL(/queue\/ESCALATED\/all\/$/);
  await expect("the filter was not kept", '#state option[value="ESCALATED"][selected]');
  await expect("the filter shows no case", "#cases .case");

  await page.click('nav a:has-text("Lab")');
  await page.click("details:has(#fault-complete) > summary");
  await page.selectOption("#fault-complete", "FABRICATED_QUOTE");
  // With the keyboard, from the button.
  await page.focus("form:has(#fault-complete) button");
  await page.keyboard.press("Enter");
  await page.waitForURL(/lab\/complete\/FABRICATED_QUOTE\/$/);
  await expect("the forged quote is not marked", '.criterion:has-text("Quote not found")');
  if (await page.locator('button:has-text("Record decision")').isEnabled()) problems.push("visit: a decision can be sent");
  await page.click('a:has-text("See a case that was decided")');
  await expect("the decided case shows no decision", 'h2:has-text("Approved")');

  await page.click('nav a:has-text("Evaluations")');
  await page.selectOption("#candidate", "lenient-2.1");
  await page.click('button:has-text("Run evaluation")');
  await page.waitForURL(/evaluations\/lenient-2\.1\/$/);
  await expect("the gate did not refuse the release", 'h2:has-text("gate refused")');

  await page.goto("nowhere/at/all").catch(() => {});
  problems.splice(0, problems.length, ...problems.filter((p) => !p.includes("nowhere/at/all")));
  await page.click('a:has-text("Go to the queue")');
  if (new URL(page.url()).pathname !== PREFIX) problems.push(`visit: the missing page leads to ${page.url()}`);
  await page.context().close();
}

async function withoutJavaScript(browser, base) {
  const page = await openPage(browser, base, { javaScriptEnabled: false });
  await page.goto("lab/");
  if (await page.locator("form button").first().isEnabled()) problems.push("no JavaScript: a button that cannot work looks usable");
  if (!(await page.locator("noscript, .demo-note").first().innerText()).includes("need JavaScript")) problems.push("no JavaScript: nothing explains why");
  await page.goto("./");
  await page.click("#cases a >> nth=0");
  if (await page.locator("#map").count() !== 1) problems.push("no JavaScript: a case cannot be read");
  await page.context().close();
}

let browser;
try {
  await new Promise((resolve) => { server.listen(0, "127.0.0.1", resolve); });
  const base = `http://127.0.0.1:${server.address().port}${PREFIX}`;
  browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || undefined });
  const half = Math.ceil(PAGES.length / 2);
  await Promise.all(THEMES.flatMap((theme) =>
    [PAGES.slice(0, half), PAGES.slice(half)].map((some) => sweep(browser, base, theme, some))));
  await Promise.all([visit(browser, base), withoutJavaScript(browser, base)]);
} catch (error) {
  problems.push(`stopped early: ${error.message}`);
} finally {
  await browser?.close();
  server.close();
}

const unique = [...new Set(problems)];
console.log(`${checked} views checked (${PAGES.length} pages, ${THEMES.length} themes, ${WIDTHS.length} widths)`);
console.log(unique.length ? unique.join("\n") : "No problems found.");
process.exitCode = unique.length ? 1 : 0;
