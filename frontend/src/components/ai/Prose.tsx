import { Fragment, type ReactNode } from "react";

/**
 * Minimal, safe Markdown for assistant answers: paragraphs, headings, bullet
 * and numbered lists, **bold**, *italic*, `code`, fenced code blocks and
 * [S1]-style source tags. Everything is rendered as React text nodes; no
 * HTML from the model is ever injected.
 */
function inline(text: string, onSource?: (tag: string) => void, known?: Set<string>): ReactNode[] {
  const out: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[S\d+\])/g;
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(pattern)) {
    if (m.index! > last) out.push(text.slice(last, m.index));
    const token = m[0];
    if (token.startsWith("**")) out.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`")) out.push(<code key={key++} className="rounded bg-sunken px-1 py-px font-mono text-[0.85em]">{token.slice(1, -1)}</code>);
    else if (token.startsWith("[S")) {
      const tag = token.slice(1, -1);
      out.push(
        known?.has(tag) ? (
          <button key={key++} type="button" onClick={() => onSource?.(tag)} className="mx-0.5 inline-flex -translate-y-0.5 items-center rounded bg-accent-soft px-1 font-mono text-[0.6875rem] font-semibold text-accent hover:bg-accent hover:text-white" aria-label={`Source ${tag}`}>
            {tag}
          </button>
        ) : null,
      );
    } else out.push(<em key={key++}>{token.slice(1, -1)}</em>);
    last = m.index! + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Prose({ text, onSource, knownSources }: { text: string; onSource?: (tag: string) => void; knownSources?: Set<string> }) {
  const blocks: ReactNode[] = [];
  const lines = text.replace(/\r/g, "").split("\n");
  let i = 0;
  let key = 0;
  const il = (s: string) => inline(s, onSource, knownSources);
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={key++} className="overflow-x-auto rounded-xl bg-sunken px-4 py-3 font-mono text-sm leading-relaxed">{code.join("\n")}</pre>);
    } else if (/^#{1,4}\s/.test(line)) {
      blocks.push(<p key={key++} className="mt-2 font-display text-lg font-medium">{il(line.replace(/^#+\s/, ""))}</p>);
      i++;
    } else if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, ""));
      blocks.push(<ul key={key++} className="list-disc space-y-1 pl-5">{items.map((t, n) => <li key={n}>{il(t)}</li>)}</ul>);
    } else if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*\d+[.)]\s+/, ""));
      blocks.push(<ol key={key++} className="list-decimal space-y-1 pl-5">{items.map((t, n) => <li key={n}>{il(t)}</li>)}</ol>);
    } else if (!line.trim()) {
      i++;
    } else {
      const para: string[] = [];
      while (i < lines.length && lines[i].trim() && !/^(```|#{1,4}\s|\s*[-*]\s+|\s*\d+[.)]\s+)/.test(lines[i])) para.push(lines[i++]);
      blocks.push(<p key={key++}>{para.map((p, n) => <Fragment key={n}>{n > 0 && <br />}{il(p)}</Fragment>)}</p>);
    }
  }
  return <div className="space-y-3 text-[0.9375rem] leading-relaxed">{blocks}</div>;
}
