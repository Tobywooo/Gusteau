# Putting Gusteau online

About 30 minutes, once. After this, every push to `main` updates Azure and the site by itself.

| Step | Where | Time |
|---|---|---|
| 1. Function App | Azure portal | Done (`func-app-gusteau`) |
| 2. Add secrets and variables | GitHub | 10 min |
| 3. Deploy and import recipes | GitHub Actions | 10 min |
| 4. Start the site | Unraid | 5 min |
| 5. Connect the domain | Cloudflare | 10 min |

## 1. Azure

The Function App `func-app-gusteau` exists and is connected to this repository. Connecting it made a deploy login and three
`AZUREAPPSERVICE_...` secrets, which `deploy-backend.yml` uses. The portal's own workflow file was removed because it expects
the app in the repository root.

To rebuild from nothing, create a Function App in the portal (Flex Consumption, Python 3.13) and connect it to GitHub under
**Deployment Center**. Then update the three secret names in `deploy-backend.yml`.

Gusteau shares folio_ai's AI Search service but uses its own index (`gusteau-recipes`).

## 2. GitHub

Repository **Settings → Secrets and variables → Actions**. "Same as folio_ai" means the value already in folio_ai's
`.env` file.

| Secrets | Value |
|---|---|
| `AZURE_STORAGE_CONNECTION_STRING` | The storage account created with the Function App → Access keys → Connection string |
| `AZURE_SEARCH_API_KEY`, `LLM_API_KEY`, `EMBEDDING_API_KEY` | Same as folio_ai |

| Variables | Value |
|---|---|
| `AZURE_SEARCH_ENDPOINT` | Same as folio_ai |
| `LLM_API_BASE_URL`, `LLM_MODEL` | Same as folio_ai |
| `EMBEDDING_API_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | Same as folio_ai |
| `ASR_MODEL` (optional) | Name of the speech model, such as `qwen3-asr`. Leave it out to use the browser's speech service. |

Don't copy folio_ai's `AZURE_SEARCH_INDEX_NAME` or its storage connection string. Gusteau uses its own.

## 3. Deploy and import

In the **Actions** tab:

1. Run **Deploy backend (Azure Functions)**. It ends by checking that the app is healthy.
2. Run **Import recipes**. It loads about 3,750 recipes in roughly 5 minutes.
3. Check that **Build site image** has succeeded. Run it if it hasn't.
4. On your GitHub profile, open **Packages → gusteau-web → Package settings** and make sure the package is **Public**, so
   Unraid can download it. The image contains no keys.

## 4. Unraid

In the Unraid terminal:

```bash
mkdir -p /mnt/user/appdata/gusteau && cd /mnt/user/appdata/gusteau
curl -O https://raw.githubusercontent.com/Tobywooo/Gusteau/main/deploy/update.sh
curl -o .env https://raw.githubusercontent.com/Tobywooo/Gusteau/main/deploy/.env.example
chmod 600 .env
nano .env
bash update.sh
```

In `.env`, set `BACKEND_ORIGIN` to the Function App's default domain and `BACKEND_FUNCTION_KEY` to its default key (Azure
portal → Function App → Functions → App keys).

Open `http://<unraid-ip>:8085`. The site should load and show recipes. The microphone won't work yet, because browsers only
allow it on `https`.

For automatic updates, add a script in the **User Scripts** plugin that runs every 5 minutes (`*/5 * * * *`):

```bash
#!/bin/bash
bash /mnt/user/appdata/gusteau/update.sh
```

After changing `.env`, run `bash update.sh --force`.

## 5. Cloudflare

In the Zero Trust dashboard, add the login before the address, so the site is never open to everyone:

1. **Access → Applications → Add → Self-hosted.** Domain `gusteau.tobywong.ai`, with a policy that allows only your email.
2. **Networks → Tunnels → your tunnel → Public hostnames → Add.** Hostname `gusteau.tobywong.ai`, service
   `http://<unraid-ip>:8085`.

## 6. Check it

- `https://gusteau.tobywong.ai` asks you to sign in, then shows recipes with photos.
- Open a recipe, press **Start cooking**, then **Next**.
- Press the microphone, allow access, and say "How do I know when this is done?" The reply should be spoken.
- Turn on **Hands-free** and say "Next".

## If something is wrong

| What you see | Likely cause |
|---|---|
| Site loads, recipes don't | Wrong `BACKEND_ORIGIN` or key in Unraid's `.env`. Run `docker logs gusteau-web`. |
| "No recipes match that" for everything | **Import recipes** hasn't been run |
| Recipes open, but Gusteau can't answer | The model API at `api.tobywong.ai` is down |
| First request is slow | Azure had gone to sleep. The site wakes it when it opens. |
| `update.sh` can't pull the image | The GitHub package is still private (step 3) |
| "Login failed" in Deploy backend | The identity only trusts the `main` branch. Run the workflow from `main`. |
