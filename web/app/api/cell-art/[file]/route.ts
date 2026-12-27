import { readFile } from "fs/promises";
import path from "path";
import { NextResponse } from "next/server";

// Cell pictures are painted while the server runs. A production server only
// serves the public/ files that existed when it started, so pictures added later
// are served from here (see the fallback rewrite in next.config.js).
export const dynamic = "force-dynamic";

const ART_DIR = path.join(process.cwd(), "public", "assets", "cells");
const SAFE_NAME = /^[a-z0-9_-]+\.jpg$/i;

export async function GET(
  _request: Request,
  { params }: { params: { file: string } },
) {
  if (!SAFE_NAME.test(params.file)) {
    return new NextResponse("Not found", { status: 404 });
  }
  try {
    const bytes = await readFile(path.join(ART_DIR, params.file));
    return new NextResponse(bytes, {
      headers: {
        "Content-Type": "image/jpeg",
        "Cache-Control": "public, max-age=3600",
      },
    });
  } catch {
    return new NextResponse("Not found", { status: 404 });
  }
}
