import type { Review } from "./api";

export function AccountDigits({ account, compare, verified = false }: { account?: string | null; compare?: string | null; verified?: boolean }) {
  if (!account) return <>Unavailable</>;
  const other = compare?.replace(/\D/g, "");
  let digitIndex = (other?.length ?? 0) - account.replace(/\D/g, "").length;
  return <>{Array.from(account, (character, index) => {
    if (!/\d/.test(character)) return character;
    const previous = other?.[digitIndex++];
    return previous != null && previous !== character
      ? <span key={index} className="digit is-changed" data-verified={verified || undefined}>{character}{verified && <span className="digit-before" aria-hidden="true">{character}</span>}</span>
      : character;
  })}</>;
}

export function AccountFacts({ review, account = review.result.fields?.account }: { review: Review; account?: string | null }) {
  const saved = review.result.supplier?.account;
  return <dl className="acct-compare" aria-label="Account comparison">
    <div className="acct-row"><dt>On file</dt><dd>{saved || "Unavailable"}</dd></div>
    <div className="acct-row"><dt>In the message</dt><dd><AccountDigits account={account} compare={saved}/></dd></div>
  </dl>;
}
