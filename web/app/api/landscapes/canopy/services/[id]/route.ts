import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";
import {
  isLaunchable,
  serviceState,
  startService,
} from "@/utils/canopyServices";

export const dynamic = "force-dynamic";

/** Whether a Canopy service is up. Only up or down is revealed. */
export async function GET(
  _request: NextRequest,
  { params }: { params: { id: string } },
) {
  if (!isLaunchable(params.id)) {
    return NextResponse.json({ error: "Unknown service" }, { status: 404 });
  }
  return NextResponse.json({ state: await serviceState(params.id) });
}

/**
 * Start a service and return at once; the caller polls GET. Starting uses the host's
 * Docker, so it needs the same login as the Canopy's other gated services.
 */
export async function POST(
  request: NextRequest,
  { params }: { params: { id: string } },
) {
  if (!isLaunchable(params.id)) {
    return NextResponse.json({ error: "Unknown service" }, { status: 404 });
  }
  if (!isAuthenticated(request)) {
    return NextResponse.json({ error: "Login required" }, { status: 401 });
  }
  return NextResponse.json(
    { state: await startService(params.id) },
    { status: 202 },
  );
}
