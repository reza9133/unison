// The commitment a player sends to `commit`: sha256 of the UTF-8 text  unison/1|<round id>|<player address, lower case>|<answer>|<salt>
// It has to match the contract byte for byte, so the tests compare it with the contract's own `commitment_of` view.
// Usage: node scripts/commit.mjs <round id> <player address> <answer> <salt>
import { createHash, randomBytes } from "node:crypto";

export const SALT_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;

export function commitmentOf(roundId, player, answer, salt) {
  if (!SALT_PATTERN.test(salt)) throw new Error("The salt needs 8 to 64 letters, digits, '-' or '_'.");
  return createHash("sha256").update(`unison/1|${roundId}|${String(player).toLowerCase()}|${answer}|${salt}`, "utf8").digest("hex");
}

export const newSalt = () => randomBytes(16).toString("hex");

if (import.meta.url === `file://${process.argv[1]}`) {
  const [id, player, answer, salt] = process.argv.slice(2);
  if (salt === undefined) {
    console.error("usage: node scripts/commit.mjs <round id> <player address> <answer> <salt>");
    process.exit(2);
  }
  console.log(commitmentOf(id, player, answer, salt));
}
