import { accountHref } from '@/window/account'

describe('accountHref', () => {
  it('names the account page, the page it was opened from and the system on the canvas', () => {
    expect(accountHref('https://cloud.test/account', 'engines', 'https://cloud.test/systems/s1?x=1', 'copper cathode')).toBe(
      'https://cloud.test/account/engines?back=https%3A%2F%2Fcloud.test%2Fsystems%2Fs1%3Fx%3D1&name=copper%20cathode',
    )
  })

  it('leaves out the name for the profile page and for a system with none', () => {
    expect(accountHref('https://cloud.test/account', 'profile', 'https://cloud.test/systems/s1?x=1', null)).toBe(
      'https://cloud.test/account?back=https%3A%2F%2Fcloud.test%2Fsystems%2Fs1%3Fx%3D1',
    )
  })
})
