import type { Box } from './boxes.ts'

export interface Project {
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
}

// How to look for a class: words for it, and the least confidence by model.
export interface ClassHint {
  prompt: string
  thresholds: Record<string, number>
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
  done: boolean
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

async function request<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.json().then((b) => b.detail, () => null)
    throw new Error(typeof detail === 'string' ? detail : `request failed (${response.status})`)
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
  create: (body: {
    name: string
    folder: string
    classes: string[]
    filter?: { labels: string[]; sources: string[] }
    paths?: string[]
  }) => request<Project>('/api/projects', 'POST', body),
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
