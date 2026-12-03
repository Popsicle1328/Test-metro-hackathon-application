# SocietyShare visual hotfix — 2026-12-03

## Fixed

1. Replaced the original `Got things lying unused?` headline with exactly:
   **Why purchase something you need for a few hours when someone in your own community already has it?**
2. Removed the advertisement/demo-code strip from the standalone home screen.
3. Added descriptive stock-photo thumbnails to listing cards and item details, with category fallback for newly posted items. Photos are illustrative and require internet access.
4. Kept the original standalone prototype functional, including its demo sign-in and localStorage data.
5. Included a root-level `index.html` so GitHub Pages can deploy the fixed frontend from repository root.
6. Improved full-stack image failure fallback. The full-stack UI already used the requested headline and had no advertisement banner.

## Deploy quick hotfix to GitHub Pages

If you are hosting the original standalone HTML on GitHub Pages, **replace your repository-root `index.html`** with the `index.html` from this archive, commit it, then open your GitHub Pages link and hard-refresh. No backend is required for the standalone demo; its accounts/listings are browser-only demo data.

If you are running FastAPI/Cloud Run, update `app/static/app.js` and `app/static/styles.css` as well; the original standalone `index.html` is not the FastAPI-served page.

The stock photos come from Unsplash and may be approximate matches. For real listings, replace illustrative photos with photos supplied by the owners.
