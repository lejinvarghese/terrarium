import { promises as fs } from "fs";
import { join } from "path";

/** The repo's data/ directory, where the engine writes its logs. */
export const DATA_DIR = join(process.cwd(), "..", "data");

/** Parse a JSON-lines log, skipping blank or damaged lines. A missing file is an empty log. */
export async function readJsonl(file: string): Promise<Record<string, any>[]> {
  try {
    const text = await fs.readFile(join(DATA_DIR, file), "utf8");
    return text
      .split("\n")
      .filter(Boolean)
      .flatMap((line) => {
        try {
          return [JSON.parse(line)];
        } catch {
          return [];
        }
      });
  } catch {
    return [];
  }
}
