// Which child did the speaker name? Used so that "कबीर का वज़न…" is never saved on another child's record.
import { norm } from "./numparse";

export interface NamedChild { id: string; name_hi?: string | null; name_en?: string | null }

const words = (s: string) => norm(s).split(/[^\p{L}\p{M}]+/u).filter(Boolean);
const firstNames = (c: NamedChild) => [c.name_hi, c.name_en].flatMap((n) => (n ? words(n).slice(0, 1) : []));

export type Mention = { kind: "current" } | { kind: "none" } | { kind: "other"; children: NamedChild[] };

export function mentionedChild(transcript: string, current: NamedChild, roster: NamedChild[]): Mention {
  const said = new Set(words(transcript));
  const named = (c: NamedChild) => firstNames(c).some((n) => said.has(n));
  if (named(current)) return { kind: "current" };
  const others = roster.filter((c) => c.id !== current.id && named(c));
  return others.length ? { kind: "other", children: others } : { kind: "none" };
}
