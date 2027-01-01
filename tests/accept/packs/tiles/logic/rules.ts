type State = { target: number[]; tiles: number[][] };

export function nextMove(s: State) {
  const far = (t: number[]) => t.reduce((sum, v, i) => sum + Math.abs(v - s.target[i]), 0);
  const best = s.tiles.map(far).indexOf(Math.min(...s.tiles.map(far)));
  return [{ tap: [80 + 150 * best, 400] }];
}
