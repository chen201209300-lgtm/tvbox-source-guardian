# TVBox 源管家

Cloudflare Pages deployment instructions are being prepared. See this README for setup.

## Deploy
Connect this private GitHub repository to Cloudflare Pages using Workers & Pages → Create → Pages → Connect to Git. Select `main`, use no framework preset, leave build command empty, and publish the repository root (`/`). Cloudflare will provide a public `*.pages.dev` URL.

## Current scope
The dashboard reports HTTP reachability, JSON parseability and latency for explicitly listed, authorized endpoints in `sources.json`. It does not crawl third-party aggregate configurations, establish copyright authorization, or confirm playback. The source list is intentionally empty until authorized endpoints are added.

GitHub Actions checks listed endpoints every six hours and updates `results.json`.
