import { NextRequest, NextResponse } from "next/server";
import {
  COOKIE_NAME,
  codeIsValid,
  cookieDomain,
  readAuthConfig,
  signedSession,
  tooManyAttempts,
} from "@/utils/auth";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  if (tooManyAttempts(request)) {
    return NextResponse.json(
      { success: false, error: "Too many attempts; wait a minute." },
      { status: 429 },
    );
  }

  const config = readAuthConfig();
  if (!config) {
    return NextResponse.json(
      { success: false, error: "Access control is not configured." },
      { status: 500 },
    );
  }

  const body = await request.json().catch(() => ({}));
  if (!codeIsValid(body?.code, config.accessCodes)) {
    return NextResponse.json({ success: false });
  }

  const response = NextResponse.json({ success: true });
  response.cookies.set(COOKIE_NAME, signedSession(config), {
    domain: cookieDomain(request),
    path: "/",
    httpOnly: true,
    sameSite: "lax",
    secure: request.headers.get("x-forwarded-proto") === "https",
    maxAge: Math.floor(config.cookieMaxAge / 1000),
  });
  return response;
}
