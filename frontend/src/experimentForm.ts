import { ApiError, errorMessage } from './api'
import type { EventKind, ExperimentDraft, MarketFactor, Policy, ScheduledEvent } from './api'

export const policies: Record<Policy, string> = {
  random: 'Random', heuristic: 'Rule-based', q_learning: 'Q-learning',
}

export const eventKinds: Record<EventKind, string> = {
  scarcity: 'Resource scarcity', localized_shortage: 'Localized shortage',
  economic_crisis: 'Economic crisis', recovery: 'Resource recovery',
}

export const eventDescriptions: Record<EventKind, string> = {
  scarcity: 'Food grows back more slowly across the entire map during the event.',
  economic_crisis: 'Market prices, wages, or available jobs change during the event. Choose which values change and by how much.',
  localized_shortage: 'Food grows back more slowly inside the selected rectangle during the event.',
  recovery: 'Food grows back faster across the map during the event, up to each patch’s capacity.',
}

export const marketFactors: Record<MarketFactor, string> = {
  buyPrice: 'Buy price', sellPrice: 'Sell price', wage: 'Wage', jobs: 'Jobs',
}

export const regionFields = ['xMin', 'xMax', 'yMin', 'yMax'] as const
export const maxSeed = '18446744073709551615'
export const maxEvents = 32

export const defaults = {
  width: 20, height: 20, population: 50, duration: 1000, snapshotEvery: 100,
  energyCap: 100, initialEnergy: 100, initialMoney: 50,
}

export const villageExample: ExperimentDraft = {
  name: 'Village example',
  config: {
    schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1,
    width: 12, height: 12, population: 10, duration: 100, snapshotEvery: 1,
    energyCap: 100, initialEnergy: 100, initialMoney: 50,
    seed: '42', policy: 'heuristic', events: [],
  },
}

export type FieldErrors = Record<string, string>
export type FormProblem = { message: string; fields: FieldErrors }

export function readDraft(values: FormData, eventCount: number): ExperimentDraft {
  const string = (name: string) => String(values.get(name) ?? '')
  const number = (name: string) => Number(string(name))
  const factor = (name: string) => ({
    numerator: number(`${name}.numerator`), denominator: number(`${name}.denominator`),
  })
  const events = Array.from({ length: eventCount }, (_, index): ScheduledEvent => {
    const path = `config.events.${index}`
    const kind = string(`${path}.kind`) as EventKind
    const event = {
      eventId: string(`${path}.eventId`), kind,
      trigger: number(`${path}.trigger`), duration: number(`${path}.duration`),
    }
    if (kind === 'economic_crisis') {
      return { ...event, market: {
        buyPrice: factor(`${path}.market.buyPrice`), sellPrice: factor(`${path}.market.sellPrice`),
        wage: factor(`${path}.market.wage`), jobs: factor(`${path}.market.jobs`),
      } }
    }
    const regeneration = factor(`${path}.regeneration`)
    if (kind !== 'localized_shortage') return { ...event, regeneration }
    return { ...event, regeneration, region: {
      xMin: number(`${path}.region.xMin`), xMax: number(`${path}.region.xMax`),
      yMin: number(`${path}.region.yMin`), yMax: number(`${path}.region.yMax`),
    } }
  })
  return {
    name: string('name').trim(),
    config: {
      schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1, seed: string('config.seed'),
      width: number('config.width'), height: number('config.height'),
      population: number('config.population'), duration: number('config.duration'),
      snapshotEvery: number('config.snapshotEvery'), energyCap: number('config.energyCap'),
      initialEnergy: number('config.initialEnergy'), initialMoney: number('config.initialMoney'),
      policy: string('config.policy') as Policy, events,
    },
  }
}

export function localFields(draft: ExperimentDraft): FieldErrors {
  const fields: FieldErrors = {}
  const { name, config } = draft
  if (!name) fields.name = 'Enter an experiment name.'
  if (config.seed.length === maxSeed.length && config.seed > maxSeed) {
    fields['config.seed'] = `Enter a seed no greater than ${maxSeed}.`
  }
  return fields
}

export function formProblem(error: unknown, draft?: ExperimentDraft): FormProblem {
  const fields: FieldErrors = {}
  let message = errorMessage(error)
  if (!(error instanceof ApiError)) return { message, fields }
  for (const issue of error.fields) {
    const path = issue.field.replace(/^body\./, '')
    const detail = issue.message ?? fieldMessage(issue.code)
    if (path === 'body' || path === 'config' || path === 'config.events') {
      message = issue.message ?? message
      const related = draft && relatedFields(detail, draft)
      if (related) for (const field of related) fields[field] = detail
    } else if (path.endsWith('.market')) {
      fields[`${path}.buyPrice.numerator`] = detail
    } else if (path.endsWith('.region')) {
      fields[`${path}.xMax`] = detail
    } else if (path.endsWith('.regeneration')) {
      fields[`${path}.numerator`] = detail
    } else {
      fields[path] = detail
    }
  }
  if (error.code === 'incompatible_checkpoint' || (error.code === 'not_found' && message === 'checkpoint not found')) {
    fields.checkpointId = message
  }
  if (error.code === 'snapshot_budget_exceeded') fields['config.snapshotEvery'] = message
  return { message, fields }
}

function fieldMessage(code: string) {
  if (code === 'missing' || code === 'string_too_short') return 'Enter a value.'
  if (code.includes('greater_than') || code.includes('less_than')) return 'Enter a value within the allowed range.'
  if (code === 'int_type') return 'Enter a whole number.'
  if (code === 'string_pattern_mismatch') return 'Use the indicated format.'
  return 'The API rejected this value.'
}

function relatedFields(message: string, { config }: ExperimentDraft) {
  if (message.includes('initial_energy')) return ['config.initialEnergy']
  if (message.includes('energy_cap')) return ['config.energyCap']
  if (message.includes('initial_money')) return ['config.initialMoney']
  if (message.toLowerCase().includes('seed')) return ['config.seed']

  const result: string[] = []
  const seen = new Set<string>()
  for (const [index, event] of config.events.entries()) {
    const prefix = `config.events.${index}`
    const region = event.region
    if (message.includes('trigger') && event.trigger >= config.duration) result.push(`${prefix}.trigger`)
    if (message.includes('unique') && seen.has(event.eventId)) result.push(`${prefix}.eventId`)
    if (message.includes('region') && region) {
      if (region.xMin >= region.xMax || region.xMax > config.width) result.push(`${prefix}.region.xMax`)
      if (region.yMin >= region.yMax || region.yMax > config.height) result.push(`${prefix}.region.yMax`)
    }
    if (message.includes('multiplier') || message.includes('regeneration')) {
      const { regeneration, market, kind } = event
      if (regeneration) {
        const ratio = regeneration.numerator / regeneration.denominator
        if (ratio > 4 || (kind === 'recovery' ? ratio < 1 : ratio > 1)) {
          result.push(`${prefix}.regeneration.numerator`)
        }
      }
      if (market) for (const [key, ratio] of Object.entries(market)) {
        if (ratio.numerator > 4 * ratio.denominator) result.push(`${prefix}.market.${key}.numerator`)
      }
    }
    seen.add(event.eventId)
  }
  return result
}
