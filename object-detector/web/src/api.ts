import type { Box } from './boxes.ts'

export type CategoryUse = 'box' | 'context' | 'ignore'

export interface Project {
  // What was chosen for a category of label, where not the usual.
  categories: Record<string, CategoryUse>
  id: number
  name: string
  folder: string
  classes: string[]
  images: number
  done: number
  // Boxes of each class on labelled photos.
  class_boxes: Record<string, number>
  // Boxes the model is unsure of, and things it is sure of that have none.
  to_review: number
  class_hints: Record<string, ClassHint>
  // Unlabelled photos nothing has looked for boxes on.
  unsearched: number
  // Unlabelled photos with a place in the order to label them in.
  prioritised: number
  saving: { to: SaveTo; place: Place | null }
  // Photos with boxes a person has yet to confirm.
  drafts: number
  // Confirmed photos whose boxes are only in files.
  in_files: number
  mode: Mode
  // Photos in the mode, and how many of them are labelled.
  mode_images: number
  mode_done: number
}

// Where boxes are kept.
export interface SaveTo {
  db: boolean
  coco: boolean
  yolo: boolean
}

// `base` is the folder the files go in. What is there already that a format would
// replace is only known for a new project.
export interface Place {
  base: string
  photos: string
  in_the_way?: { coco: string[]; yolo: string[] }
}

// A project after changing where it saves, and what was read from its files.
export interface Saved {
  project: Project
  created: number
  updated: number
  unread: { position: number; path: string; error: string }[]
  // Classes to add before some of those can be read.
  classes: string[]
}

export type ModeKind = 'all' | 'label' | 'similar' | 'review' | 'missing'

// Which of a project's photos to work through.
export interface Mode {
  kind: ModeKind
  labels: string[]
  sources: string[]
  words: string
}

export type NewMode = Partial<Mode> & { kind: ModeKind; paths?: string[] }

// Where a photo is in the mode; `place` is null for one that isn't in it, and
// `next` is then the mode's first.
export interface Around {
  place: number | null
  previous: number | null
  next: number | null
}

// How to look for a class: words for it, and the least confidence by model.
export interface ClassHint {
  prompt: string
  thresholds: Record<string, number>
  // Other names photos' labels have for it.
  aliases: string[]
}

// What a photo's image-level labels say may be on it; `class_name` is null for a
// label that is no class here.
export interface Clue {
  class_name: string | null
  labels: string[]
  sources: string[]
}

// Where the champion is sure of something the labels don't have.
export interface Finding {
  id: number
  kind: 'missing' | 'wrong_class'
  class_name: string
  x: number
  y: number
  width: number
  height: number
  score: number
}

export interface ImageRecord {
  position: number
  path: string
  width: number
  height: number
  // A person confirmed its boxes.
  done: boolean
  draft: boolean
  // It was confirmed at some time.
  confirmed: boolean
  // The last change, and the last one that is in files.
  revision: number
  written: number
  write_error: string | null
  // Why its boxes couldn't be read from its file; there are none here then.
  read_error: string | null
  labels: Record<string, string[]>
  clues: Clue[]
  // Its labels that say something of the whole photo.
  context: string[]
  // Classes a person said aren't there.
  absent: string[]
  boxes: Box[]
  findings: Finding[]
}

export interface Listing {
  path: string
  folders: string[]
  images: number
}

export interface LabelSummary {
  images: number
  with_labels: number
  unreadable: number
  sources: string[]
  labels: [string, number][]
  uses?: Record<string, CategoryUse>
}

export type JobKind = 'similar' | 'suggest' | 'train' | 'tune' | 'promote' | 'prioritise'

export interface Job {
  id: number
  kind: JobKind
  params: { project_id?: number } & Record<string, unknown>
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  message: string
  result: Record<string, unknown> | null
  created_at: string
  // Set on a job waiting to try again.
  not_before: string | null
  // From 0 to 1, when the job can tell.
  progress: number | null
  history: { at: string; message: string; progress: number | null }[]
}

// `project` is the one in the way, when that is why it was refused.
export class RequestError extends Error {
  readonly project?: number
  constructor(message: string, project?: number) {
    super(message)
    this.project = project
  }
}

async function request<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const said = await response.json().catch(() => null)
    const detail = said?.detail
    throw new RequestError(
      typeof detail === 'string' ? detail : `request failed (${response.status})`,
      said?.project,
    )
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

const project = (id: number) => `/api/projects/${id}`

export const api = {
  folders: (path: string) => request<Listing>(`/api/folders?path=${encodeURIComponent(path)}`),
  labels: (path: string, sources: string[]) =>
    request<LabelSummary>(
      `/api/folders/labels?${new URLSearchParams([['path', path], ...sources.map((s) => ['source', s])])}`,
    ),
  projects: () => request<Project[]>('/api/projects'),
  project: (id: number) => request<Project>(project(id)),
  place: (path: string) => request<Place>(`/api/folders/place?${new URLSearchParams({ path })}`),
  saveTo: (id: number, to: SaveTo) => request<Saved>(`${project(id)}/save-to`, 'PUT', to),
  sync: (id: number) => request<Saved>(`${project(id)}/sync`, 'POST', {}),
  labelAgain: (id: number, position: number) =>
    request<ImageRecord>(`${project(id)}/images/${position}/again`, 'POST', {}),
  setCategories: (id: number, categories: Record<string, CategoryUse>) =>
    request<Project>(`${project(id)}/categories`, 'PUT', { categories }),
  create: (body: {
    name: string
    folder: string
    classes: string[]
    save_to: SaveTo
    categories: Record<string, CategoryUse>
  }) =>
    request<Project>('/api/projects', 'POST', body),
  setMode: (id: number, mode: NewMode) => request<Project>(`${project(id)}/mode`, 'PUT', mode),
  projectLabels: (id: number, sources: string[]) =>
    request<LabelSummary>(
      `${project(id)}/labels?${new URLSearchParams(sources.map((s) => ['source', s]))}`,
    ),
  refresh: (id: number) =>
    request<{ project: Project; added: number; missing: number; unreadable: number }>(
      `${project(id)}/refresh`,
      'POST',
      {},
    ),
  around: (id: number, position: number) =>
    request<Around>(`${project(id)}/images/${position}/around`),
  tighten: (id: number, position: number, box: Box) =>
    request<Box>(`${project(id)}/images/${position}/tighten`, 'POST', box),
  worker: () => request<{ running: boolean }>('/api/worker'),
  reviewed: (id: number, position: number, box: Box) =>
    request<ImageRecord>(`${project(id)}/images/${position}/reviewed`, 'POST', box),
  dismiss: (id: number, position: number, finding: number) =>
    request<ImageRecord>(`${project(id)}/images/${position}/findings/${finding}/dismissed`, 'POST', {}),
  nextUnsure: (id: number, after: number) =>
    request<{ position: number | null }>(`${project(id)}/next-unsure?after=${after}`),
  remove: (id: number) => request<void>(project(id), 'DELETE'),
  setClasses: (id: number, classes: string[]) =>
    request<Project>(`${project(id)}/classes`, 'PUT', { classes }),
  setHints: (id: number, hints: Record<string, ClassHint>) =>
    request<Project>(`${project(id)}/hints`, 'PUT', { hints }),
  image: (id: number, position: number) =>
    request<ImageRecord>(`${project(id)}/images/${position}`),
  imageUrl: (id: number, position: number) => `${project(id)}/images/${position}/file`,
  save: (id: number, position: number, boxes: Box[], done: boolean) =>
    request<ImageRecord>(`${project(id)}/images/${position}`, 'PUT', { boxes, done }),
  setClues: (id: number, position: number, absent: string[], added: string[]) =>
    request<ImageRecord>(`${project(id)}/images/${position}/clues`, 'PUT', { absent, added }),
  missing: (id: number) => request<{ photos: number }>(`${project(id)}/missing`),
  folderOrder: (id: number) =>
    request<Project>(`${project(id)}/priorities`, 'PUT', { positions: [] }),
  nextUnlabelled: (id: number, after: number) =>
    request<{ position: number | null }>(`${project(id)}/next-unlabelled?after=${after}`),
  datasetUrl: (id: number, format: 'coco' | 'yolo') => `${project(id)}/dataset?format=${format}`,
  folderClasses: (path: string) =>
    request<[string, number][]>(`/api/folders/classes?${new URLSearchParams({ path })}`),
  folderImages: (path: string, labels: string[]) =>
    request<string[]>(
      `/api/folders/images?${new URLSearchParams([['path', path], ...labels.map((l) => ['label', l])])}`,
    ),
  thumbnail: (path: string) => `/api/thumbnail?path=${encodeURIComponent(path)}`,
  jobs: () => request<Job[]>('/api/jobs'),
  job: (id: number) => request<Job>(`/api/jobs/${id}`),
  cancel: (id: number) => request<Job>(`/api/jobs/${id}/cancel`, 'POST', {}),
  addJob: (kind: JobKind, params: object) => request<Job>('/api/jobs', 'POST', { kind, params }),
}
