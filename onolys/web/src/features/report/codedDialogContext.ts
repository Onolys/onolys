import { createContext, useContext } from "react";

export interface CodedDialogApi {
  /** Open the coded transcript, scrolled to utterance `n` (1-based) when given. */
  open: (n?: number) => void;
}

export const CodedDialogContext = createContext<CodedDialogApi | null>(null);

/** Let evidence links open the shared transcript modal and fail early outside its provider. */
export function useCodedDialog(): CodedDialogApi {
  const dialog = useContext(CodedDialogContext);
  if (!dialog) throw new Error("Coded transcript dialog is unavailable.");
  return dialog;
}
