import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";

export const dynamic = "force-dynamic";

/** Whether this browser holds a live login; the cookie itself is not readable by scripts. */
export async function GET(request: NextRequest) {
  return NextResponse.json({ authenticated: isAuthenticated(request) });
}
