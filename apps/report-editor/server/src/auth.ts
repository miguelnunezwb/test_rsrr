import type { Request } from "express";

export type AppUser = {
  userId: string;
  email: string;
  username: string;
};

export function usernameFromEmail(email: string): string {
  const trimmed = email.trim();
  const at = trimmed.indexOf("@");
  return at > 0 ? trimmed.slice(0, at) : trimmed;
}

export function userFromRequest(req: Request): AppUser {
  const email = String(
    req.header("x-forwarded-email") ||
      process.env.DEV_USER_EMAIL ||
      "",
  ).trim();
  const userId = String(
    req.header("x-forwarded-user") ||
      process.env.DEV_USER_ID ||
      email ||
      "local-dev",
  ).trim();
  const resolvedEmail = email || `${userId}@localhost`;
  return {
    userId,
    email: resolvedEmail,
    username: usernameFromEmail(resolvedEmail),
  };
}
