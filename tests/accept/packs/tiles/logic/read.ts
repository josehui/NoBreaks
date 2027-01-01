// The region starts at (60, 380) on a 720x1600 screen. Sizes below are inside that region.
type Picture = { width: number; height: number; data: Uint8Array }; // RGBA, row by row
type State = { target: number[]; tiles: number[][] };

const at = (p: Picture, x: number, y: number) => Array.from(p.data.slice((y * p.width + x) * 4, (y * p.width + x) * 4 + 3));

export function read(p: Picture): State {
  return { target: at(p, 300, 80), tiles: [0, 1, 2, 3].map((i) => at(p, 80 + 150 * i, 400)) };
}
