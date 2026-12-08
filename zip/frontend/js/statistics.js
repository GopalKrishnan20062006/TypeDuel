export function formatTime(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) return "—";
  const safe = Math.max(0, Math.floor(Number(seconds)));
  return `${String(Math.floor(safe / 60)).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
}

export function setProgress(element, value) {
  const bounded = Math.max(0, Math.min(100, Number(value) || 0));
  element.style.width = `${bounded}%`;
}
