/**
 * Server-side access control, shared with the auth proxies in src/authentication.
 *
 * Access codes and the cookie secret live only in src/authentication/config.json.
 * A login sets a signed cookie holding its own expiry; nothing here runs in the browser,
 * so codes are never shipped to visitors and a cookie cannot be typed in by hand.
 * The cookie format is the one cookie-parser reads in src/authentication/server.js.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";
import type { NextRequest } from "next/server";

export const COOKIE_NAME = "terrarium_auth";
const SESSION_PREFIX = "v1.";

interface AuthConfig {
  accessCodes: string[];
  cookieSecret: string;
  cookieMaxAge: number;
}

export function readAuthConfig(): AuthConfig | null {
  try {
    const configPath = path.join(
      process.cwd(),
      "..",
      "src",
      "authentication",
      "config.json",
    );
    const config = JSON.parse(fs.readFileSync(configPath, "utf-8"));
    if (!config.cookieSecret || !Array.isArray(config.accessCodes)) return null;
    return {
      accessCodes: config.accessCodes,
      cookieSecret: config.cookieSecret,
      cookieMaxAge: config.cookieMaxAge ?? 86_400_000,
    };
  } catch (error) {
    console.error("Failed to read auth config:", error);
    return null;
  }
}

const squash = (value: unknown) =>
  String(value ?? "")
    .replace(/[^A-Za-z0-9]/g, "")
    .toUpperCase();
const digest = (value: unknown) =>
  crypto.createHash("sha256").update(squash(value)).digest();

/** Letters and digits only, any case, compared in constant time. */
export function codeIsValid(code: unknown, codes: string[]): boolean {
  if (squash(code).length === 0) return false;
  const candidate = digest(code);
  return codes
    .map((c) => crypto.timingSafeEqual(candidate, digest(c)))
    .some(Boolean);
}

function mac(value: string, secret: string): string {
  return crypto
    .createHmac("sha256", secret)
    .update(value)
    .digest("base64")
    .replace(/=+$/, "");
}

/** A new session cookie value in cookie-parser's signed format ("s:value.signature"). */
export function signedSession(config: AuthConfig): string {
  const value = `${SESSION_PREFIX}${Date.now() + config.cookieMaxAge}`;
  return `s:${value}.${mac(value, config.cookieSecret)}`;
}

function sessionIsLive(raw: string | undefined, secret: string): boolean {
  if (!raw) return false;
  let cookie = raw;
  if (!cookie.startsWith("s:")) {
    try {
      cookie = decodeURIComponent(cookie);
    } catch {
      return false;
    }
  }
  if (!cookie.startsWith("s:")) return false;

  const signed = cookie.slice(2);
  const dot = signed.lastIndexOf(".");
  if (dot < 0) return false;
  const value = signed.slice(0, dot);
  const given = Buffer.from(signed.slice(dot + 1));
  const expected = Buffer.from(mac(value, secret));
  if (given.length !== expected.length) return false;
  if (!crypto.timingSafeEqual(given, expected)) return false;
  if (!value.startsWith(SESSION_PREFIX)) return false;
  return Number(value.slice(SESSION_PREFIX.length)) > Date.now();
}

export function isAuthenticated(request: NextRequest): boolean {
  const config = readAuthConfig();
  if (!config) return false;
  return sessionIsLive(
    request.cookies.get(COOKIE_NAME)?.value,
    config.cookieSecret,
  );
}

/** Cookie domain that is shared by every *.mutatedterrarium.com service. */
export function cookieDomain(request: NextRequest): string | undefined {
  const host = (
    request.headers.get("x-forwarded-host") ||
    request.headers.get("host") ||
    ""
  ).split(":")[0];
  return host.endsWith("mutatedterrarium.com")
    ? ".mutatedterrarium.com"
    : undefined;
}

// At most 10 code attempts per minute per client.
const attempts = new Map<string, number[]>();
const WINDOW_MS = 60_000;
const MAX_ATTEMPTS = 10;

export function tooManyAttempts(request: NextRequest): boolean {
  const client =
    request.headers.get("cf-connecting-ip") ||
    request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ||
    "unknown";
  const now = Date.now();
  const recent = (attempts.get(client) ?? []).filter(
    (t) => now - t < WINDOW_MS,
  );
  recent.push(now);
  attempts.set(client, recent);
  return recent.length > MAX_ATTEMPTS;
}
