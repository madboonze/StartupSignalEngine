import { api, Summary, Watch } from "./api";

export type View =
  | { name: "monitor" } | { name: "signals" } | { name: "watch" } | { name: "help" }
  | { name: "news"; topic: string }
  | { name: "company"; slug: string } | { name: "compare"; slugs: string[] };

export const GUIDE: [string, [string, string, string][]][] = [
  ["FIND AND TRACK", [
    ["NEWS [topic]", "Recent Indian startup headlines, to discover companies (needs internet)", "NEWS fintech"],
    ["ADD <name> [website]", "Start tracking a company", "ADD Example Co example.com"],
    ["SITE <ticker> <website>", "Set or correct the website; posts linking it always count", "SITE exampleco example.com"],
    ["MATCH <ticker> NAME", "Count the name on its own (distinctive names only)", "MATCH exampleco NAME"],
    ["MATCH <ticker> <words>", "Count the name only beside one of these words", "MATCH exampleco fintech, payments"],
    ["MATCH <ticker> DOMAIN", "Count the website only (default, no news)", "MATCH exampleco DOMAIN"],
    ["FETCH <ticker> [days]", "Get Hacker News posts and Indian news headlines", "FETCH exampleco 90"],
    ["REMOVE <ticker>", "Delete a company and its posts", "REMOVE exampleco"],
  ]],
  ["ANALYSE", [
    ["MON", "All companies at a glance (F2)", "MON"],
    ["<ticker>", "Open one company: chart, signals, posts", "exampleco"],
    ["SIG", "Every unusual change, with the reason (F3)", "SIG"],
    ["CMP <t1> <t2> [t3] [t4]", "Side-by-side comparison (F4)", "CMP quillbyte ferrodyne"],
  ]],
  ["KEEP TRACK", [
    ["WATCH <ticker>", "Add to your watchlist", "WATCH exampleco"],
    ["UNWATCH <ticker>", "Remove from your watchlist", "UNWATCH exampleco"],
    ["NOTE <ticker> <text>", "Save a research note (replaces the last one)", "NOTE exampleco Call founder"],
    ["WL", "Watchlist, notes and alerts (F5)", "WL"],
  ]],
  ["PRACTISE AND HELP", [
    ["DEMO", "Load made-up data to practise with", "DEMO"],
    ["CLEARDEMO", "Remove the made-up data", "CLEARDEMO"],
    ["HELP", "This guide (F1)", "HELP"],
  ]],
];

type Result = { view?: View; message: string };

function find(companies: Summary[], token: string | undefined): Summary {
  const key = (token ?? "").toLowerCase();
  if (!key) throw new Error("Missing ticker.");
  const exact = companies.find((c) => c.slug === key);
  if (exact) return exact;
  const matches = companies.filter((c) => c.slug.startsWith(key));
  if (matches.length === 1) return matches[0];
  throw new Error(matches.length ? `Ambiguous ticker: ${matches.map((c) => c.slug.toUpperCase()).join(", ")}` : `Unknown command or ticker: ${key.toUpperCase()}`);
}

export async function runCommand(input: string, companies: Summary[]): Promise<Result> {
  const [head = "", ...rest] = input.trim().split(/\s+/);
  const command = head.toUpperCase();
  switch (command) {
    case "": return { message: "" };
    case "HELP": return { view: { name: "help" }, message: "" };
    case "MON": return { view: { name: "monitor" }, message: "" };
    case "SIG": return { view: { name: "signals" }, message: "" };
    case "NEWS": return { view: { name: "news", topic: rest.join(" ") }, message: "" };
    case "WL": return { view: { name: "watch" }, message: "" };
    case "CMP": {
      const slugs = rest.length ? rest.map((t) => find(companies, t).slug) : companies.slice(0, 4).map((c) => c.slug);
      const unique = [...new Set(slugs)];
      if (unique.length < 2 || unique.length > 4) throw new Error("CMP needs 2 to 4 different companies.");
      return { view: { name: "compare", slugs: unique }, message: "" };
    }
    case "WATCH": case "UNWATCH": {
      const company = find(companies, rest[0]);
      await api(`/watchlist/${company.slug}`, command === "WATCH" ? "PUT" : "DELETE",
        command === "WATCH" ? await existing(company.slug) : undefined);
      return { view: { name: "watch" }, message: `${command} ${company.slug.toUpperCase()} done.` };
    }
    case "NOTE": {
      const company = find(companies, rest[0]);
      await api(`/watchlist/${company.slug}`, "PUT", { ...(await existing(company.slug)), note: rest.slice(1).join(" ") });
      return { view: { name: "watch" }, message: "Note saved." };
    }
    case "ADD": {
      const domain = rest.length > 1 && rest[rest.length - 1].includes(".") ? rest.pop()! : "";
      const result = await api<{ slug: string; message: string }>("/companies", "POST", { name: rest.join(" "), domain });
      return { view: { name: "company", slug: result.slug }, message: `${result.message} Next: FETCH ${result.slug.toUpperCase()}` };
    }
    case "FETCH": {
      const company = find(companies, rest[0]);
      const result = await api<{ message: string }>(`/companies/${company.slug}/fetch`, "POST", { days: Number(rest[1] ?? 30) });
      return { view: { name: "company", slug: company.slug }, message: result.message };
    }
    case "SITE": case "MATCH": {
      const company = find(companies, rest[0]);
      const value = rest.slice(1).join(" ");
      if (!value) throw new Error(command === "SITE" ? "SITE <ticker> <domain>" : "MATCH <ticker> DOMAIN | NAME | word, word");
      const result = await api<{ message: string }>(`/companies/${company.slug}`, "PATCH",
        command === "SITE" ? { domain: value } : { match_rule: value });
      return { view: { name: "company", slug: company.slug }, message: result.message };
    }
    case "REMOVE": {
      const company = find(companies, rest[0]);
      if (rest[0].toLowerCase() !== company.slug) throw new Error(`Type the full ticker: REMOVE ${company.slug.toUpperCase()}`);
      const result = await api<{ message: string }>(`/companies/${company.slug}`, "DELETE");
      return { view: { name: "monitor" }, message: result.message };
    }
    case "DEMO": case "CLEARDEMO": {
      const result = await api<{ message: string }>("/demo", command === "DEMO" ? "POST" : "DELETE");
      return { view: { name: "monitor" }, message: result.message };
    }
    default:
      if (rest.length) throw new Error(`Unknown command: ${command}. Type HELP.`);
      return { view: { name: "company", slug: find(companies, head).slug }, message: "" };
  }
}

async function existing(slug: string) {
  const entry = (await api<Watch[]>("/watchlist")).find((w) => w.slug === slug);
  return { note: entry?.note ?? "", alert_min_severity: entry?.alert_min_severity ?? "medium" };
}
