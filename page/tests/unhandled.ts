type Listener = (reason: unknown) => void

const node = globalThis as unknown as {
  process: {
    on(event: 'unhandledRejection', listener: Listener): void
    off(event: 'unhandledRejection', listener: Listener): void
  }
}

export async function unhandledDuring(run: () => Promise<void>): Promise<unknown[]> {
  const unhandled: unknown[] = []
  const record: Listener = (reason) => {
    unhandled.push(reason)
  }
  node.process.on('unhandledRejection', record)
  try {
    await run()
    await new Promise((settled) => setTimeout(settled, 20))
  } finally {
    node.process.off('unhandledRejection', record)
  }
  return unhandled
}
