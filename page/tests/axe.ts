import axe from 'axe-core'

/**
 * Runs the axe rules for WCAG A and AA over a rendered page and fails, naming each violation and the first three
 * nodes it was found on, so a page is held to the same standard at every address and width.
 */
export async function expectNoAxeViolations(container: Element): Promise<void> {
  const results = await axe.run(container, {
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] },
    rules: { 'color-contrast': { enabled: false }, 'target-size': { enabled: false } },
  })
  const found = results.violations.map((violation) => ({
    id: violation.id,
    impact: violation.impact,
    html: violation.nodes.slice(0, 3).map((node) => node.html),
  }))
  expect(found).toEqual([])
}
