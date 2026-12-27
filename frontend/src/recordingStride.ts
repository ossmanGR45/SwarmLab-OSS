export function recordingStride(duration: number, count: number) {
  return Math.ceil(duration / Math.floor(10000 / count))
}
