// What training and tuning can change: src/models.py's TrainParams, in words.
export const HYPERPARAMETERS = [
  { key: 'variant', name: 'Size', range: 'nano, small, medium', normal: 'medium',
    about: 'Which RF-DETR model is trained. Bigger is usually more accurate, and slower with more GPU memory.' },
  { key: 'epochs', name: 'Epochs', range: '1 to 300', normal: '30',
    about: 'Passes over the training photos. Too few underfits; too many can learn the photos by heart.' },
  { key: 'batch_size', name: 'Batch size', range: '1 to 32', normal: '4',
    about: 'Photos on the GPU at once. Limited by its memory.' },
  { key: 'grad_accum_steps', name: 'Accumulation', range: '1 to 32', normal: '4',
    about: 'Batches added up before the model is updated. Batch size times this is the effective batch.' },
  { key: 'lr', name: 'Learning rate', range: 'above 0, to 0.01', normal: '0.0001',
    about: 'How big each update is for the detection layers. Too high is unstable; too low learns slowly.' },
  { key: 'lr_encoder', name: 'Encoder learning rate', range: 'above 0, to 0.01', normal: '0.00015',
    about: 'The same for the pretrained image encoder. A low value keeps more of what it already knows.' },
  { key: 'weight_decay', name: 'Weight decay', range: '0 to 0.1', normal: '0.0001',
    about: 'Pulls weights towards zero, against learning the photos by heart.' },
] as const

// Used by every run and not changeable here: RF-DETR 1.14.1's defaults. Check
// them again when it is upgraded (its TrainConfig).
export const FIXED = [
  { name: 'Optimizer', value: 'AdamW', about: 'Adam, with weight decay applied apart from the gradients. Betas 0.9 and 0.999.' },
  { name: 'Schedule', value: 'step', about: 'Learning rates drop tenfold after 100 epochs, so a shorter run keeps them constant.' },
  { name: 'Warm-up', value: 'none', about: 'Full learning rate from the first step.' },
  { name: 'Layer decay', value: '0.8', about: 'Each earlier layer of the image encoder learns this much slower than the one after it.' },
  { name: 'Component decay', value: '0.7', about: 'The decoder learns at this fraction of its rate.' },
  { name: 'Gradient clipping', value: '0.1', about: 'Caps the size of one update, against unstable training.' },
  { name: 'Weight averaging (EMA)', value: '0.993', about: 'A running average of the weights is what gets scored and saved.' },
  { name: 'Precision', value: 'bf16', about: 'Mixed precision on this GPU: faster and uses less memory.' },
  { name: 'Augmentation', value: 'flip, crop, scale', about: 'Half the photos are mirrored; some are randomly cropped; the training size varies from batch to batch.' },
  { name: 'Resolution', value: '384, 512, 576', about: 'Pixels square for nano, small and medium.' },
  { name: 'Kept checkpoint', value: 'best mAP50-95', about: 'The epoch scoring highest on the validation photos.' },
] as const

export type Settings = Record<(typeof HYPERPARAMETERS)[number]['key'], string | number>

export interface Trial {
  score: number | null
  seconds: number
  error: string | null
  settings: Settings | null
}

// The highest scoring trial's place in the list, if any scored.
export function bestTrial(trials: Trial[]) {
  let best: number | undefined
  trials.forEach((trial, i) => {
    if (trial.score != null && (best === undefined || trial.score > (trials[best].score ?? 0))) best = i
  })
  return best
}
