/** Language options for the create form. */
export type LanguageValue = "auto" | "en-US" | "en-GB";

export interface Language {
  value: LanguageValue;
  label: string;
}

export const LANGUAGES: Language[] = [
  { value: "auto", label: "Auto-detect" },
  { value: "en-US", label: "English (US)" },
  { value: "en-GB", label: "English (UK)" },
];
export const DEFAULT_LANGUAGE: LanguageValue = LANGUAGES[0]!.value;
