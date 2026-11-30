import { getResponse } from "msw";

import { handlers } from "./handlers";

/**
 * In-page MSW for `next dev` / Playwright: resolves API requests against the same
 * handlers the Node test server uses, via the API client's fetch hook (no service
 * worker, so Next.js navigation requests are never touched).
 */
export const mockFetch: typeof fetch = async (input, init) => {
  const request = new Request(input, init);
  const response = await getResponse(handlers, request.clone());
  return response ?? fetch(input, init);
};
