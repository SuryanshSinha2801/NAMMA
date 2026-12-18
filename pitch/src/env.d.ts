declare module '*/poi_core.js' {
  export type Nav = { x0: number; z0: number; cell: number; w: number; h: number; grid: Uint8Array; clear: Float32Array; floor: Float32Array | null }
  export type Route = { ok: true; points: [number, number, number][]; length: number } | { ok: false; reason: string }
  export function decodeNav(j: unknown): Promise<Nav>
  export function makeNav(j: unknown, grid: Uint8Array, floor: Uint8Array | null): Nav
  export function snap(nav: Nav, x: number, z: number, max?: number): { ix: number; iz: number; d: number } | null
  export function blockDisc(nav: Nav, grid: Uint8Array, x: number, z: number, r: number): number
  export function route(nav: Nav, a: [number, number], b: [number, number], maxSnap?: number): Route
  export function walkTime(m: number): string
}
declare module '*/story.js' {
  export function mountStory(section: HTMLElement, o?: { base?: string | ((file: string) => string) }): () => void
}
interface ImportMetaEnv { readonly VITE_TOUR_URL?: string; readonly VITE_TOUR_QR?: string }
declare module '*/room.js' {
  export type Room = { size(): void; box(): [number, number]; cover(): number; draw(s: Record<string, unknown>): void; loadWalk(f?: (i: number) => void): Promise<void>; camAt(i: number): { p: number[]; f: number[]; s: number } }
  export function openRoom(o: { gl: HTMLCanvasElement; top: HTMLCanvasElement; base?: string | ((file: string) => string); lite?: boolean; maxDpr?: number }): Promise<Room | null>
}
