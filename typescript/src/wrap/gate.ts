import type { MemoryEntry } from "../memories.js";

const ACK_WORDS = new Set(
  `thanks thank thx ty you so much very many ok okay kk yes yeah yep yup no nope nah sure great
  cool nice perfect perfectly awesome good fine lgtm works worked working got it sounds sound
  looks look please do go ahead continue proceed done alright right wonderful excellent amazing
  brilliant appreciated appreciate cheers hi hello hey bye goodbye that this thats all for now
  then will lol haha the and just really too again also well indeed exactly correct agreed
  agree understood makes sense love is was`.split(/\s+/),
);
const ACK_OPENERS = new Set(
  `thanks thank thx ty ok okay kk yes yeah yep yup no nope nah sure great cool nice perfect
  awesome good fine lgtm sounds looks got hi hello hey cheers lol haha alright`.split(/\s+/),
);

export function worthRecall(said: string): boolean {
  const text = said.trim();
  if (!text || text.startsWith("/")) return false;
  if (text.includes("?")) return true;
  const words = text.toLowerCase().match(/[a-z]+/g) ?? [];
  const extra = words.filter((w) => w.length > 1 && !ACK_WORDS.has(w));
  if (!extra.length) return false;
  return !(extra.length === 1 && ACK_OPENERS.has(words[0]!));
}

export function markOf(memory: MemoryEntry): string {
  const ref = memory.type === "known" ? memory.raw.ref : memory.ref;
  return typeof ref === "string" && ref
    ? ref
    : memory.text.split(/\s+/).filter(Boolean).join(" ").slice(0, 200);
}

export function relevant(
  memories: readonly MemoryEntry[],
  shown: ReadonlySet<string>,
): MemoryEntry[] {
  const kept: MemoryEntry[] = [];
  let past = false;
  for (const memory of memories) {
    if (memory.type === "excerpt") past = true;
    else if (past) continue;
    if (!shown.has(markOf(memory))) kept.push(memory);
  }
  return kept;
}

const OPENS =
  "\u003c\u00ab\u2039\u02c2\u1438\u2329\u27e8\u27ea\u276c\u276e\u2770\u2991\u29fc\u3008\u300a\ufe3d\ufe3f\ufe64\uff1c\u226a";
const CLOSES =
  "\u003e\u00bb\u203a\u02c3\u1433\u232a\u27e9\u27eb\u276d\u276f\u2771\u2992\u29fd\u3009\u300b\ufe3e\ufe40\ufe65\uff1e\u226b";
const MARKUP = new Map<string, string>([
  ...[...OPENS].map((c): [string, string] => [c, "("]),
  ...[...CLOSES].map((c): [string, string] => [c, ")"]),
  ["&", "+"],
]);
const MARKED = new RegExp(`[${[...MARKUP.keys()].join("")}]`, "gu");

export function inert(text: string): string {
  return text
    .replace(/\p{Cf}/gu, "")
    .replace(MARKED, (c) => MARKUP.get(c) ?? c)
    .replace(/[\s\p{Cc}]+/gu, " ")
    .trim();
}

const SECRET = "[secret]";
const SECRETS: [RegExp, string][] = [
  [
    /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)/g,
    SECRET,
  ],
  [
    new RegExp(
      "\\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_\\-]{16,}" +
        "|(?<![A-Za-z0-9_\\-])(?:tm|ax)_(?=[A-Za-z0-9_\\-]{0,42}[A-Z0-9])" +
        "[A-Za-z0-9_\\-]{43}(?![A-Za-z0-9_\\-])" +
        "|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}" +
        "|glpat-[A-Za-z0-9_\\-]{16,}" +
        "|xox[abposr]-[A-Za-z0-9\\-]{10,}" +
        "|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}" +
        "|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}" +
        "|AIza[0-9A-Za-z_\\-]{30,}" +
        "|npm_[A-Za-z0-9]{30,}" +
        "|pypi-[A-Za-z0-9_\\-]{40,}" +
        "|hf_[A-Za-z0-9]{30,})",
      "g",
    ),
    SECRET,
  ],
  [/\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/g, SECRET],
  [/\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}/gi, `$1 ${SECRET}`],
  [/\b([a-z][a-z0-9+.-]*:\/\/[^\s:/@]+):[^\s@/]+@/gi, `$1:${SECRET}@`],
  [
    /(["']?[A-Za-z0-9_-]*(?:passw(?:or)?d|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential|auth[_-]?key)[A-Za-z0-9_-]*["']?\s*[:=]\s*)("[^"\n]*"|'[^'\n]*'|[^\s,;"'}{)]+)/gi,
    `$1${SECRET}`,
  ],
];
const DIGITS = /(?<![\w])\+?\d(?:[ .-]?\d){6,}(?![\w])/g;

function luhn(digits: string): boolean {
  let total = 0;
  [...digits].reverse().forEach((d, i) => {
    let n = Number(d) * (i % 2 ? 2 : 1);
    if (n > 9) n -= 9;
    total += n;
  });
  return total % 10 === 0;
}

function numberShown(found: string): string {
  const digits = found.replace(/\D/g, "");
  if (digits.length >= 13 && digits.length <= 19 && luhn(digits)) return "[card number]";
  if (digits.length <= 15 && (digits.length >= 9 || found.startsWith("+"))) return "[phone number]";
  return found;
}

export function queryText(text: string, redact: boolean): string {
  let out = text;
  for (const [pattern, replacement] of SECRETS) out = out.replace(pattern, replacement);
  return redact ? out.replace(DIGITS, numberShown) : out;
}
