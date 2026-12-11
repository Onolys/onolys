import type { Options } from '@/api';

export function optionsFixture(engineIds = ['miti']): Options {
  return {
    tasks: [
      { id: 'coding', label: 'Coding', engines: engineIds, model_kinds: ['chat'] },
      { id: 'clinician_detection', label: 'Clinician detection', engines: [], model_kinds: ['chat', 'classifier'] },
    ],
    engines: engineIds.map(id => ({ id, label: id, engine: id, prod: id === 'miti', model_kind: 'chat' })),
    models: [{
      id: 'claude', label: 'Claude', kind: 'chat', context_tokens: 1000, max_output_tokens: 100,
      tiers: [{ id: 'sonnet', efforts: ['low'], default_effort: 'low' }],
    }],
    defaults: { engines: engineIds, selection: { models: ['claude'], tiers: ['sonnet'], efforts: ['low'] }, label: 'Default' },
  };
}
