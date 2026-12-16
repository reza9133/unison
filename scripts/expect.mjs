// What a finished round must have paid, computed from its public state alone. The live run uses it to check the chain,
// and the test suite feeds it rounds produced by the contract itself, so the two can never drift apart.
// Usage as a program: reads {"row": ..., "seats": [...]} on stdin and prints {"pay": [...], "host": "..."}.
const MIN_PLAYERS = 3;

export function expectedSettlement(row, seats) {
  const stake = BigInt(row.stake);
  const prize = BigInt(row.prize);
  const n = seats.length;
  const pay = new Array(n).fill(0n);
  let host = 0n;
  const revealed = seats.flatMap((s, i) => (s.revealed ? [i] : []));
  const split = (pool, idx) => {
    const k = BigInt(idx.length);
    return [pool / k, pool - (pool / k) * k];
  };
  const sharedAmongRevealers = () => {
    const forfeits = BigInt(n - revealed.length) * stake;
    if (revealed.length === 0) return forfeits; // nobody revealed: the host keeps the forfeits
    const [share, dust] = split(forfeits, revealed);
    revealed.forEach((i, k) => (pay[i] = stake + share + (k === 0 ? dust : 0n)));
    return 0n;
  };
  switch (row.state) {
    case "FOCUSED": {
      const win = seats.flatMap((s, i) => (s.won ? [i] : []));
      const pot = prize + BigInt(n - win.length) * stake;
      const [share, dust] = split(pot, win);
      win.forEach((i, k) => (pay[i] = stake + share + (k === 0 ? dust : 0n)));
      break;
    }
    case "SCATTERED":
      host = prize + sharedAmongRevealers();
      break;
    case "VOID":
      if (n < MIN_PLAYERS) {
        pay.fill(stake);
        host = prize;
      } else {
        host = prize + sharedAmongRevealers();
      }
      break;
    case "CANCELLED":
      host = prize;
      break;
    default:
      throw new Error(`round is not finished (${row.state})`);
  }
  return { pay, host };
}

export const totalLocked = (row, seats) => BigInt(row.prize) + BigInt(seats.length) * BigInt(row.stake);

if (import.meta.url === `file://${process.argv[1]}`) {
  let input = "";
  for await (const chunk of process.stdin) input += chunk;
  const { row, seats } = JSON.parse(input);
  const { pay, host } = expectedSettlement(row, seats);
  console.log(JSON.stringify({ pay: pay.map(String), host: host.toString() }));
}
