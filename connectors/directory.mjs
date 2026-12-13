// Only the approved snapshot reaches the handler. No destination links are followed.
import { BasicCrawler, log } from "@crawlee/basic";
import { load } from "cheerio";
import { readFileSync, writeFileSync } from "node:fs";

log.setLevel(log.LEVELS.ERROR);
const spec = JSON.parse(readFileSync(0, "utf8"));
let complete = false;
const crawler = new BasicCrawler({
  maxRequestRetries: 0,
  async requestHandler({ request, pushData }) {
    const $ = load(readFileSync(spec.path));
    const areas = $(spec.selector || "a[href]");
    const links = new Set();
    areas
      .filter("a[href]")
      .add(areas.find("a[href]"))
      .each((_, el) => {
        const href = $(el).attr("href");
        if (!URL.canParse(href, request.url)) return;
        const url = new URL(href, request.url);
        if (
          ["http:", "https:"].includes(url.protocol) &&
          url.hostname !== new URL(request.url).hostname
        ) {
          links.add(url.href);
        }
      });
    if (links.size) await pushData([...links].sort().map((url) => ({ url })));
    complete = true;
  },
});
await crawler.run([spec.base]);
if (!complete) throw new Error("Crawlee could not process the directory");
const { items } = await crawler.getData();
writeFileSync("results.json", JSON.stringify(items));
