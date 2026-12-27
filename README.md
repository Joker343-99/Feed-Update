# thomastrader.com — Auto-Updating Briefings Starter Kit

This folder gives you a zero-cost, automated pipeline using **GitHub + GitHub Actions + Netlify**:

- `index.html` — Your complete public site (automatically pulls `./briefings.json` on page load).
- `my_notes.json` — Your own written briefings (always pinned at the top and never overwritten).
- `briefings.json` — The combined live feed served to visitors.
- `scripts/fetch_briefings.py` — Zero-dependency Python script that pulls open global alerts from **GDACS**, **NASA EONET v3**, and **USGS M5.0+ Earthquakes** and merges them with `my_notes.json`.
- `.github/workflows/update-briefings.yml` — Runs automatically every 6 hours (and includes a manual **Run workflow** button).

## 5-Step Setup

1. **Create a GitHub repository:** Sign in to [github.com](https://github.com), click **New repository** (e.g., `thomastrader-site`), and make it Public or Private.
2. **Upload these files:** Upload everything inside this folder (`index.html`, `my_notes.json`, `briefings.json`, `scripts/`, and `.github/`) to the root of your repo. *(Tip: When uploading via browser, make sure the `.github/workflows/update-briefings.yml` file is included—or create `.github/workflows/update-briefings.yml` via GitHub's "Add file → Create new file" button.)*
3. **Connect GitHub to your existing Netlify site:**
   - Open your existing **`thomastrader`** site in [app.netlify.com](https://app.netlify.com).
   - Go to **Site configuration → Build & deploy → Continuous deployment → Link repository**.
   - Authorize GitHub, select `thomastrader-site`, leave the Build command blank, set Publish directory to `.` (or blank), and save.
4. **Run the first auto-pull:** In your GitHub repo, open the **Actions** tab → **Auto-Update Global Briefings** → **Run workflow**. Within 30 seconds it will populate `briefings.json`, and Netlify will automatically deploy the update to `thomastrader.com`.
5. **Publish your own briefings anytime:** Edit `my_notes.json` directly on GitHub (or use **+ New Briefing → Export JSON** on your site and paste your entries into `my_notes.json`), then click **Run workflow** (or wait for the next 6-hour sync).
