// Use Mailpop's real extractor and scorer on explicit role mailboxes only.
import { readFileSync, writeFileSync } from "node:fs";
import { load } from "cheerio";
import { extractEmails } from "mailpop/dist/extractor.js";
import {
  getEmailBaseScore,
  scoreDiscoveredEmail,
} from "mailpop/dist/scorer.js";

const { path, base } = JSON.parse(readFileSync(0, "utf8"));
const $ = load(readFileSync(path));
const host = new URL(base).hostname.replace(/^www\./, "");
const candidates = new Map();
$("a[href]").each((_, el) => {
  const href = $(el).attr("href").trim();
  const match = /^mailto:([a-z0-9._+-]+@[a-z0-9.-]+)(?:\?.*)?$/i.exec(href);
  if (!match) return;
  const email = match[1].toLowerCase();
  if (email.split("@")[1] !== host || getEmailBaseScore(email).type !== "role")
    return;
  const [item] = extractEmails(
    '<a href="mailto:' + email + '">Contact</a>',
    base,
    "",
    0,
  );
  if (!item || item.email !== email) return;
  candidates.set(email, {
    email,
    score: scoreDiscoveredEmail(item, host),
    source: base,
  });
  if (candidates.size >= 25) return false;
});
writeFileSync("results.json", JSON.stringify([...candidates.values()]));
