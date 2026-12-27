import { expect, test } from 'vitest'
import { recordingStride } from './recordingStride'

test('fits whole batches inside the recording limit', () => {
  expect(recordingStride(3333, 12)).toBe(5)
  for (let agents = 1; agents <= 50; agents++) {
    for (const duration of [100, 200, 3333, 9999, 10000]) {
      const stride = recordingStride(duration, agents)
      expect(Math.ceil(duration / stride) * agents).toBeLessThanOrEqual(10000)
    }
  }
})
