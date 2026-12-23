// This function runs inside a detached, offline Chromium page.
export async function compose({ maps, frames, curves, survivors, captions, duration, screen, atlas }) {
  const canvas = document.createElement('canvas')
  const c = canvas.getContext('2d', { alpha: false })
  const img = async url => {
    const image = new Image()
    image.src = url
    await image.decode()
    return image
  }
  const ui = await img(screen)
  const sheet = await img(atlas)
  for (const k of Object.keys(maps)) maps[k] = await img(maps[k])
  const paper = '#f4f7ee', ink = '#101923', soft = '#b1c4d3', mint = '#92efbd'
  const gold = '#ffda77', coral = '#ff937b', panel = '#1c2b39', line = '#354757'
  const ease = v => 1 - (1 - Math.max(0, Math.min(1, v))) ** 3
  function box(x, y, w, h, fill, radius = 0) {
    c.fillStyle = fill
    c.beginPath()
    c.roundRect(x, y, w, h, radius)
    c.fill()
  }
  function text(s, x, y, size, color = paper, weight = 700, align = 'left', mono = false) {
    c.font = weight + ' ' + size + 'px ' + (mono ? 'Consolas, monospace' : '"Segoe UI", Arial, sans-serif')
    c.textAlign = align
    c.textBaseline = 'alphabetic'
    c.fillStyle = color
    c.letterSpacing = mono ? '0px' : (-size * .028) + 'px'
    const w = c.measureText(s).width
    if ((align === 'left' && x + w > canvas.width - 16) || (align === 'center' && w > canvas.width - 32)) {
      throw Error('Text overflow: ' + s)
    }
    c.fillText(s, x, y)
  }
  const mono = (s, x, y, size = 30, color = soft, align = 'left') => text(s, x, y, size, color, 600, align, true)
  function logo(x, y) {
    for (let i = 0; i < 9; i++) box(x + i % 3 * 15, y + Math.floor(i / 3) * 15, 10, 10, mint, 2)
    text('SwarmLab', x + 58, y + 36, 44)
  }
  function crop(pic, sx, sy, sw, sh, x, y, w, h, radius = 24) {
    c.save()
    c.beginPath()
    c.roundRect(x, y, w, h, radius)
    c.clip()
    c.imageSmoothingEnabled = pic === ui
    c.drawImage(pic, sx, sy, sw, sh, x, y, w, h)
    c.restore()
  }
  function sprite(index, x, y, size) {
    c.imageSmoothingEnabled = false
    c.drawImage(sheet, index % 16 * 16, Math.floor(index / 16) * 16, 16, 16, x, y, size, size)
  }
  function headline(a, b, color = mint) {
    text(a, 58, 218, 85)
    text(b, 58, 311, 85, color)
  }
  function cover() {
    canvas.width = 1440
    canvas.height = 660
    box(0, 0, 1440, 660, ink)
    logo(60, 55)
    text('19 chances to eat.', 54, 229, 80)
    text('19 times it rested.', 54, 320, 80, gold)
    text('Inside one Q-learning decision', 60, 413, 43, paper, 500)
    box(60, 504, 430, 89, mint, 15)
    text('▶   Watch the 39s demo', 91, 561, 34, ink)
    crop(maps[34], 464, 0, 304, 304, 792, 36, 588, 588)
    box(817, 517, 537, 80, ink, 12)
    mono('AGENT 6  /  TICK 34  /  REST', 1086, 567, 30, paper, 'center')
  }
  function field(tick, zoom, before) {
    const d = frames[tick].decisions[6]
    const state = frames[tick].snapshot.state.agents[6]
    const width = 480 - 153 * zoom
    crop(maps[tick], 768 - width, 0, width, width * 0.55, 60, 382, 960, 528)
    box(85, 407, 241, 65, ink, 10)
    mono('TICK ' + tick, 205, 451, 36, paper, 'center')
    const items = [[before ? 'START ENERGY' : 'ENERGY', before ? d.energy : state.energy], [before ? 'START FOOD' : 'FOOD', before ? d.food : state.food], ['ACTION', d.executed.toUpperCase()]]
    for (const [i, [key, value]] of items.entries()) {
      const x = 64 + i * 314
      mono(key, x, 974, 28)
      text(String(value), x, 1047, 65, i === 0 ? gold : paper)
    }
  }
  function graph(seconds) {
    const last = Math.min(100, Math.round(seconds * 32))
    const x = n => 122 + n * 8.58
    const y = v => 863 - v * 1.24
    for (const v of [0, 150, 300]) {
      box(122, y(v), 858, 2, line)
      mono(String(v), 101, y(v) + 9, 27, soft, 'right')
    }
    for (const v of [0, 25, 50, 75, 100]) mono(String(v), x(v), 909, 26, soft, 'center')
    mono('AGENTS ALIVE', 60, 431, 29)
    mono('NO REGROWTH AT TICKS 30–39', 1005, 431, 27, gold, 'right')
    mono('TICKS COMPLETED', 1000, 962, 28, soft, 'right')
    for (const [key, col, name, pos] of [
      ['heuristic', mint, 'Rules', 64], ['frozen', gold, 'Trained Q', 356], ['untrained', coral, 'Untrained Q', 686],
    ]) {
      c.strokeStyle = col
      c.lineWidth = 7
      c.setLineDash(key === 'untrained' ? [14, 12] : [])
      c.beginPath()
      for (let i = 0; i <= last; i++) c.lineTo(x(i), y(curves[key][i]))
      c.stroke()
      c.setLineDash([])
      box(x(last) - 8, y(curves[key][last]) - 8, 16, 16, col, 6)
      text(name + '  ' + curves[key][last], pos, 1035, 38, col)
    }
  }
  window.draw = t => {
    if (t < 0) {
      cover()
      return canvas.toDataURL().split(',')[1]
    }
    canvas.width = 1080
    canvas.height = 1350
    const scene = captions.findLastIndex(([start]) => t >= start)
    const [start, one, two] = captions[scene]
    const s = t - start
    box(0, 0, 1080, 1350, ink)
    logo(61, 54)
    mono(['AGENT 6', 'REWIND', 'DECISION REPLAY', 'STATE ENCODING', 'AGENT 6', '30 PAIRED SEEDS', 'ONE CHECKPOINT', 'PYTHON  /  CPU'][scene], 1015, 90, 31, mint, 'right')
    c.save()
    c.translate(0, scene === 0 ? 0 : Math.round(24 * (1 - ease(s * 4))))
    if (scene === 0) {
      headline('It had food.', 'It chose to rest.', gold)
      field(52, .66 + .34 * ease(s / 4), true)
      box(85, 819, 410, 64, ink, 9)
      mono('AGENT 6  /  DIED', 111, 862, 33, gold)
    } else if (scene === 1) {
      headline('One step east.', 'One harvest.')
      const tick = s < 1.2 ? Math.round(52 - 22 * ease(s / 1.2)) : s < 1.6 ? 31 : s < 2.25 ? 32 : 33
      field(tick, .85 - .7 * ease(s / 1.25), false)
      box(85, 819, 385, 64, ink, 9)
      mono('AFTER THE ACTION', 111, 862, 33, mint)
    } else if (scene === 2) {
      headline('Rest beat Eat.', 'Here’s the ranking.', gold)
      const d = frames[34].decisions[6]
      const q = [...d.legal].sort((a, b) => b[1] - a[1])
      mono('TICK 34   /   LEGAL ACTIONS', 65, 428)
      mono('Q-VALUE', 1016, 428, 30, soft, 'right')
      q.forEach(([name, value], i) => {
        const y = 469 + 94 * i
        const color = i === 0 ? gold : name === 'eat' ? mint : paper
        box(60, y, 960, 82, i === 0 ? '#413a28' : panel, 12)
        sprite(528 + ['move_north','move_east','move_south','move_west','harvest','eat','work','buy','sell','rest','wait'].indexOf(name), 82, y + 14, 55)
        text(name[0].toUpperCase() + name.slice(1).replace('_', ' '), 163, y + 55, 42, color)
        if (value > 0) box(444, y + 33, 295 * value / q[0][1] * ease((s - i * .12) * 1.5), 16, color, 3)
        mono(value.toFixed(4), 983, y + 56, 44, color, 'right')
      })
    } else if (scene === 3) {
      headline('19 decisions.', 'Same row. Same pick.')
      const tick = Math.min(52, 34 + Math.floor(s * 4.5))
      const d = frames[tick].decisions[6]
      crop(maps[tick], 448, 0, 320, 204, 60, 378, 583, 372)
      box(664, 378, 356, 372, panel, 18)
      mono('TICK ' + tick, 706, 445, 33)
      text('Row ' + d.row, 702, 565, 72)
      text('Rest', 702, 687, 80, gold)
      mono('ENERGY BEFORE ACTING', 61, 830, 31)
      mono(String(d.energy), 1018, 830, 36, gold, 'right')
      for (let i = 0; i < 25; i++) box(62 + i * 38.5, 864, 31, 79, i < d.energy ? gold : line, 4)
      text('Energy levels 1–25 share a bucket.', 62, 1024, 46, paper)
    } else if (scene === 4) {
      headline('The last decision.', 'Tick 52.', coral)
      crop(maps[52], 370, 0, 398, 192, 60, 374, 960, 464)
      for (const [i, val] of ['1', '+1', '−2', '= 0'].entries()) {
        c.globalAlpha = .25 + .75 * ease((s - i * .6) * 2)
        const x = 157 + 248 * i
        text(val, x, 960, 84, [paper, mint, coral, gold][i], 700, 'center')
        mono(['ENERGY', 'REST', 'TICK COST', 'DEATH'][i], x, 1021, 30, soft, 'center')
      }
    } else if (scene === 5) {
      headline('30 starting worlds.', '10 agents in each.')
      graph(t - 22)
    } else if (scene === 6) {
      headline('Who survived?', 'After 100 ticks')
      for (const [i, key, label, col] of [[0,'heuristic','Rule-based',mint],[1,'frozen','Trained Q-learning',gold]]) {
        const top = 405 + 325 * i
        text(label, 62, top, 45, col)
        mono(curves[key][100] + ' / 300', 1018, top, 40, paper, 'right')
        for (const [seed, count] of survivors[key].entries()) {
          c.globalAlpha = .15 + .85 * ease((s - seed * .031 - i * .42) * 2)
          for (let k = 0; k < 10; k++) {
            box(64 + seed * 32, top + 221 - k * 21, 25, 16, k < count ? col : line, 2)
          }
        }
        c.globalAlpha = 1
      }
      mono('EACH COLUMN IS ONE VILLAGE OF 10', 60, 1058, 32)
    } else {
      headline('What would you', 'change first?', gold)
      const h = 960 * ui.height / ui.width
      crop(ui, 0, 0, ui.width, ui.height, 60, 362, 960, h, 18)
      mono('q_learning.py  /  encode_observation', 61, 949, 30, mint)
      mono('bisect_left((25, 50, 75), agent.energy)', 61, 1004, 36, paper)
      text('README  →  Reproduce the decision', 61, 1061, 36, gold)
    }
    c.restore()
    box(60, 1100, 960, 2, line)
    text(one, 540, 1178, 40, paper, 600, 'center')
    text(two, 540, 1234, 40, paper, 600, 'center')
    box(60, 1294, 960, 7, line)
    box(60, 1294, 960 * t / duration, 7, mint)
    return canvas.toDataURL().split(',')[1]
  }
}
