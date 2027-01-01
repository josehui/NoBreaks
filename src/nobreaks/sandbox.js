// Runs inside Deno, started by sandbox.py. Input: one line of JSON, then the pixels. Output: the last line is the answer.
const { stdin, exit } = Deno;
// Pack code needs none of these. Locked, not only deleted: node:worker_threads would use an object put in place of Deno,
// and a worker starts with everything back.
for (const name of ["Deno", "Worker"]) {
  Object.defineProperty(globalThis, name, { value: undefined, writable: false, configurable: false });
}
delete Navigator.prototype.gpu;

let answer;
try {
  const input = await new Response(stdin.readable).bytes();
  const end = input.indexOf(10);
  const { read, rules, width, height } = JSON.parse(new TextDecoder().decode(input.subarray(0, end)));
  // From a blob: address even static imports need permission. Imports of the main file would not.
  const load = (code) => import(URL.createObjectURL(new Blob([code], { type: "application/typescript" })));
  const reader = await load(read);
  const chooser = await load(rules);
  const state = await reader.read({ width, height, data: input.slice(end + 1) }); // a copy, so that data.buffer is only the picture
  answer = { moves: await chooser.nextMove(state) };
} catch (e) {
  answer = { error: String(e).slice(0, 300) };
}
console.log("\n" + JSON.stringify(answer));
exit(0);
