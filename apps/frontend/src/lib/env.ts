import { z } from "zod";

const envSchema = z.object({
  NEXT_PUBLIC_API_URL: z
    .url({
      message: "NEXT_PUBLIC_API_URL must be an absolute URL, e.g. http://localhost:8000/api/v1",
    })
    .transform((value) => value.replace(/\/+$/, "")),
  NEXT_PUBLIC_API_MOCKING: z.enum(["enabled", "disabled"]).default("disabled"),
});

export type Env = z.infer<typeof envSchema>;

/**
 * NEXT_PUBLIC_* values must be referenced statically so Next.js can inline them
 * into the client bundle; do not destructure `process.env`.
 */
export const env: Env = envSchema.parse({
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
  NEXT_PUBLIC_API_MOCKING: process.env.NEXT_PUBLIC_API_MOCKING || undefined,
});

export const isApiMockingEnabled = env.NEXT_PUBLIC_API_MOCKING === "enabled";
