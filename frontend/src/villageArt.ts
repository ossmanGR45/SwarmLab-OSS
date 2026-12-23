import type { Snapshot } from './api'
import type { Cell, WorldFrame } from './worldGeometry'

import sheetUrl from '../art/village.png'

export const villageSheetUrl = sheetUrl
const tileSize = 16

export function bushTile(food: number) {
  return 1 + Math.ceil(Math.max(0, Math.min(10, food)) * 3 / 10)
}

export function characterTile(id: number) {
  // An odd multiplier permutes all 512 outfits for consecutive agent IDs.
  return 16 + (id * 173 % 512)
}

export function stamp(ctx: CanvasRenderingContext2D, sheet: HTMLImageElement, tile: number,
  x: number, y: number, size: number) {
  ctx.drawImage(sheet, tile % 16 * tileSize, Math.floor(tile / 16) * tileSize, tileSize, tileSize, x, y, size, size)
}

export function groundPattern(ctx: CanvasRenderingContext2D, sheet: HTMLImageElement) {
  const ground = document.createElement('canvas')
  ground.width = ground.height = tileSize
  const brush = ground.getContext('2d')!
  stamp(brush, sheet, 0, 0, 0, tileSize)
  return ctx.createPattern(ground, 'repeat')
}

export interface VillageArt {
  sheet: HTMLImageElement
  ground: CanvasPattern | null
}

export function drawVillageTerrain(ctx: CanvasRenderingContext2D, frame: WorldFrame, snapshot: Snapshot, art: VillageArt, market: Cell) {
  const { cell, left, top, columns, rows } = frame
  ctx.imageSmoothingEnabled = false
  ctx.fillStyle = '#657f57'
  ctx.fillRect(left - cell, top - cell, (columns + 2) * cell, (rows + 2) * cell)
  for (const x of [1, Math.floor(columns / 2), columns - 2]) {
    stamp(ctx, art.sheet, 6, left + x * cell, top - cell, cell)
  }
  ctx.save()
  ctx.translate(left, top)
  ctx.scale(cell / tileSize, cell / tileSize)
  ctx.fillStyle = art.ground ?? '#94b577'
  ctx.fillRect(0, 0, columns * tileSize, rows * tileSize)
  ctx.restore()
  for (const { x, y, food } of snapshot.state.patches) {
    stamp(ctx, art.sheet, bushTile(food), left + x * cell, top + y * cell, cell)
  }
  const [x, y] = market
  stamp(ctx, art.sheet, 5, left + x * cell, top + y * cell, cell)
}
