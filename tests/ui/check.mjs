/** What every page must pass, in the application and in the read-only copy. */
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";

export const WIDTHS = [320, 768, 1280];
const RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const axeSource = await readFile(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** Check whatever is on screen now and return a list of problems. */
export async function check(page) {
  const problems = [];
  await page.evaluate(axeSource);
  const { violations } = await page.evaluate(
    (values) => globalThis.axe.run(document, { runOnly: { type: "tag", values } }), RULES);
  for (const v of violations) {
    problems.push(`${v.id} on ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(", ")}`);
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
  if (layout.overflow > 0) problems.push(`scrolls sideways by ${layout.overflow}px`);
  for (const el of layout.silent) problems.push(`button without a tooltip: ${el}`);
  for (const el of layout.small) problems.push(`target under 44px: ${el}`);
  return problems;
}
