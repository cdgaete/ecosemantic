/** What is drawn: the light or the dark theme. */
export type Theme = 'light' | 'dark'
/** What a person keeps: a fixed theme or the computer's setting. */
export type ThemeChoice = Theme | 'system'
/** The media query that says the computer's setting is dark. */
export const DARK_QUERY = '(prefers-color-scheme: dark)'

/** What a choice shows, given whether the computer is dark. */
export function themeShown(choice: ThemeChoice, dark: boolean): Theme {
  if (choice === 'system') return dark ? 'dark' : 'light'
  return choice
}
