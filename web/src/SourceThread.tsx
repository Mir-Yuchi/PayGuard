import { amount, channels } from "./api";
import type { Review } from "./api";
import type { Finding } from "./payment";

function highlighted(text: string, review: Review, rows: Finding[]) {
  const { sender, fields } = review.result;
  const terms = [sender.claimed_staff?.name, fields?.supplier, fields?.bank, fields?.account, fields?.invoice, fields?.order_ref, fields?.amount];
  const tokens = terms.flatMap((word, i) => word ? [{ word, row: i === 0 ? 0 : i <= 3 ? 1 : 2 }] : [])
    .sort((a, b) => b.word.length - a.word.length);
  if (!tokens.length) return text;
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp("(" + tokens.map(t => escape(t.word)).join("|") + ")", "ig");
  return text.split(pattern).map((part, i) => {
    const token = tokens.find(t => t.word.toLowerCase() === part.toLowerCase());
    return token ? <mark key={i} data-finding={rows[token.row].tone}>{part}</mark> : part;
  });
}

export function SourceThread({ review, rows, onEdit, busy }: {
  review: Review; rows: Finding[]; onEdit?: () => void; busy: boolean;
}) {
  const { source } = review;
  return <section className="thread" aria-labelledby="thread-title">
    <h3 id="thread-title" className="section-title">Original message <span className="section-meta">{channels[source.channel]}</span>
      {onEdit && <button className="text-action" disabled={busy} onClick={onEdit}>Edit request</button>}
    </h3>
    <ol className="bubbles">{source.text.split(/\n+/).filter(Boolean).map((line, i) =>
      <li key={i} className="bubble"><p>{highlighted(line, review, rows)}</p></li>)}</ol>
    {review.result.fields?.invoice && <dl className="message-fields">
      <dt>Sender</dt><dd>{review.result.sender.contact || source.sender || "Unknown"}</dd>
      <dt>Amount</dt><dd>{amount(review) || "Unavailable"}</dd><dt>Invoice</dt><dd>{review.result.fields.invoice}</dd></dl>}
  </section>;
}
