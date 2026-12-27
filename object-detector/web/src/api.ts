import type { Box } from './boxes.ts'

export interface Project {
  id: number
  name: string
  folder: string
  classes: string[]
  images: number
  done: number
}

export interface ImageRecord {
  position: number
  path: string
  width: number
  height: number
  done: boolean
  boxes: Box[]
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

export type JobKind = 'similar' | 'suggest' | 'train' | 'tune' | 'promote'

export interface Job {
  id: number
  kind: JobKind
  params: { project_id?: number }
  status: 'queued' | 'running' | 'done' | 'failed'
  message: string
  result: Record<string, unknown> | null
  created_at: string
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
  remove: (id: number) => request<void>(project(id), 'DELETE'),
  setClasses: (id: number, classes: string[]) =>
    request<Project>(`${project(id)}/classes`, 'PUT', { classes }),
  image: (id: number, position: number) =>
    request<ImageRecord>(`${project(id)}/images/${position}`),
  imageUrl: (id: number, position: number) => `${project(id)}/images/${position}/file`,
  save: (id: number, position: number, boxes: Box[], done: boolean) =>
    request<ImageRecord>(`${project(id)}/images/${position}`, 'PUT', { boxes, done }),
  nextUnlabelled: (id: number, after: number) =>
    request<{ position: number | null }>(`${project(id)}/next-unlabelled?after=${after}`),
  datasetUrl: (id: number, format: 'coco' | 'yolo') => `${project(id)}/dataset?format=${format}`,
  folderImages: (path: string, labels: string[]) =>
    request<string[]>(
      `/api/folders/images?${new URLSearchParams([['path', path], ...labels.map((l) => ['label', l])])}`,
    ),
  thumbnail: (path: string) => `/api/thumbnail?path=${encodeURIComponent(path)}`,
  jobs: () => request<Job[]>('/api/jobs'),
  job: (id: number) => request<Job>(`/api/jobs/${id}`),
  addJob: (kind: JobKind, params: object) => request<Job>('/api/jobs', 'POST', { kind, params }),
}
