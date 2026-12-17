// A picture's address: the file beside the page, or, in the one-file build (scripts/one_file.mjs), the copy carried inside it.
const packed = (globalThis as { __files?: Record<string, string> }).__files
export const asset = (path: string) => packed?.[path] ?? `./${path}`
