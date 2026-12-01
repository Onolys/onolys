import { LINK } from "@onolys/common";
import { useCodedDialog } from "./codedDialogContext";

/** Citation `[n]` for an utterance; opens the coded transcript at that row. */
export function UtteranceLink({ n, bracketed = false }: { n: number; bracketed?: boolean }) {
  const { open } = useCodedDialog();
  return (
    <a
      href={`#utt-${n}`}
      className={LINK}
      aria-label={`Open utterance ${n}`}
      onClick={(e) => {
        e.preventDefault();
        open(n);
      }}
    >
      {bracketed ? `[${n}]` : n}
    </a>
  );
}
