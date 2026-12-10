/** Mở/tải tệp từ chuỗi base64 do server sinh (PDF/XML dry-run): không gọi mạng ngoài, không lưu ở FE. */
function blobOf(b64: string, mime: string): Blob {
  const bin = atob(b64)
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  return new Blob([bytes], { type: mime })
}

export function saveBase64(filename: string, mime: string, b64: string): void {
  const url = URL.createObjectURL(blobOf(b64, mime))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export function openBase64(mime: string, b64: string): void {
  const url = URL.createObjectURL(blobOf(b64, mime))
  window.open(url, '_blank', 'noopener')
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
