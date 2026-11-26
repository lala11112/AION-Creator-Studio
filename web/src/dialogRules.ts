// Keyboard movement for a tablist (review U-10). Returns the next index, or null for keys it does not handle.
export function nextTabIndex(current: number, key: string, length: number): number | null {
  if (length <= 0) return null;
  if (key === "ArrowRight") return (current + 1) % length;
  if (key === "ArrowLeft") return (current - 1 + length) % length;
  if (key === "Home") return 0;
  if (key === "End") return length - 1;
  return null;
}
