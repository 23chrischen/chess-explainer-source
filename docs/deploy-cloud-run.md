# Putting Chess Explainer online with Google Cloud Run

This puts the viewer on the internet with live analysis, behind a password, on your own domain. It costs nothing
while idle. About 1.5 hours the first time, most of it waiting (builds, DNS, certificates).

What you get: one container with the web app and Stockfish. Cloud Run starts it when someone visits and stops it
when they leave. Visitors enter a shared password; games are analysed on the server and are not stored.

You need a Google account, a credit or debit card (Google requires billing to be switched on even for the free
tier), and this repository checked out on your computer.

> Prices and free tiers change. As I last knew them, Cloud Run's free tier covered about 180,000 vCPU-seconds a
> month, roughly 1,800 analysed games with the settings below. Check the
> [pricing page](https://cloud.google.com/run/pricing) before relying on it.

## A. Google Cloud account and project (about 30 minutes)

1. Sign in at <https://console.cloud.google.com> and accept the terms. New accounts often get a free trial credit.
2. Create a project called `chess-explainer`. Note its **Project ID** (it has a number suffix) and its **Project
   number** (on the project dashboard).
3. Open **Billing** and link a billing account with your card. You are not charged within the free tier.
4. Install the command-line tool and log in:
   ```
   brew install --cask google-cloud-sdk
   gcloud init          # log in, pick the project, pick a region (us-central1 is a good default)
   ```
   (No Mac install? Use **Cloud Shell**, the terminal icon at the top right of the console, and `git clone` the repo
   there.)
5. Turn on the services:
   ```
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
   ```
6. **Spending alert.** Billing, Budgets & alerts, create a $5 monthly budget with alerts at 50% and 100%. It only
   emails you; the real spending cap is `--max-instances` below.

## B. Deploy (about 15 minutes, mostly the first build)

7. Make a password. Letters and digits only, so the command below can't break on commas or quotes:
   ```
   openssl rand -base64 18 | tr -dc 'A-Za-z0-9'
   ```
8. From the root of the repository:
   ```
   gcloud run deploy chess-explainer --source . --region us-central1 \
     --allow-unauthenticated --execution-environment gen2 \
     --cpu 4 --memory 2Gi --concurrency 3 \
     --min-instances 0 --max-instances 2 --timeout 900 \
     --set-env-vars "CHESS_EXPLAINER_PASSWORD=YOUR_PASSWORD,WORKERS=4"
   ```
   The first build takes 5 to 10 minutes (the Dockerfile also builds lc0 and fetches the Maia weights for the human-move model, which adds a few minutes; set `ARG MAIA_LEVELS=""` in the Dockerfile to leave the weights out). It prints a link like `https://chess-explainer-xxxx-uc.a.run.app`.

   What the settings mean:
   - `--allow-unauthenticated`: Google lets anyone reach the link; the app asks for the password itself.
   - `--cpu 4` with `WORKERS=4`: four Stockfish engines, one per CPU. Keep the two numbers equal.
   - `--max-instances 2`: the cost ceiling. Two analyses can run at once at most; more wait their turn.
   - `--min-instances 0`: it stops completely when idle, so idle costs nothing. The first visit after a quiet
     spell takes a few seconds longer.
   - `--timeout 900`: a visit may last up to 15 minutes (waiting for a turn plus analysing).
9. Open the link. The browser asks for a login: **any user name** and your password. Paste a PGN and analyse it.
10. **If the build fails** with a permission error naming the "Compute Engine default service account", run this
    and deploy again:
    ```
    gcloud projects add-iam-policy-binding PROJECT_ID \
      --member="serviceAccount:PROJECT_NUMBER-compute@developer.gserviceaccount.com" \
      --role="roles/cloudbuild.builds.builder"
    ```

## C. Your own domain (30 to 60 minutes, mostly waiting)

11. Buy a domain at a registrar such as Cloudflare Registrar, Porkbun or Namecheap (a `.com` is about $10 to $15 a
    year). Use a subdomain such as `chess.yourdomain.com`: it needs a single DNS record.
12. Prove to Google that you own the domain:
    ```
    gcloud domains verify yourdomain.com
    ```
    It opens Search Console. Choose the **Domain** option and add the TXT record it shows in your registrar's DNS
    settings, then press Verify (this can take a few minutes).
13. Connect the subdomain to the service:
    ```
    gcloud beta run domain-mappings create --service chess-explainer \
      --domain chess.yourdomain.com --region us-central1
    ```
    It prints the DNS records to add. If it says custom domains are not supported in your region, deploy in
    `us-central1`, `us-east1` or `europe-west1` instead.
14. Add the record at your registrar: for a subdomain, a **CNAME** from `chess` to `ghs.googlehosted.com.`. If your
    DNS is on Cloudflare, set the record to **DNS only** (grey cloud): proxying it breaks the live streaming of the
    analysis.
15. Wait for Google to issue the HTTPS certificate, usually 15 to 60 minutes. Check with:
    ```
    gcloud beta run domain-mappings describe --domain chess.yourdomain.com --region us-central1
    ```
    until the condition says Ready. Then `https://chess.yourdomain.com` works.

## D. Day to day

- **Share** the link and the password with friends. The password is one shared secret; anyone who has it can
  analyse games on your quota.
- **Change the password:**
  `gcloud run services update chess-explainer --region us-central1 --update-env-vars CHESS_EXPLAINER_PASSWORD=NEW`
- **Update the app:** run the deploy command from step 8 after `git pull`. (Merges to main now deploy to
  Cloudflare instead, see section E.)
- **Open it to everyone later:** remove the password with
  `gcloud run services update chess-explainer --region us-central1 --remove-env-vars CHESS_EXPLAINER_PASSWORD`.
  The limits stay on: games of up to 120 moves, and 15 analyses per hour for each visitor. Watch the billing page
  for a while first, and lower `--max-instances` if you want a tighter ceiling.
- **Logs:** console, Cloud Run, the service, Logs.
- **Stop everything:** `gcloud run services delete chess-explainer --region us-central1`.

## E. Deploy automatically from GitHub

> Since 2026-12-19 `.github/workflows/deploy.yml` deploys to Cloudflare (chessexplainer.app) instead; see the
> README. This section describes the old Cloud Run workflow, kept for reference.

The workflow deployed main every time a pull request is merged, with the same settings as step 8,
but only after the tests in `.github/workflows/tests.yml` pass on main. Deploys run one at a time. You can also
start one by hand: GitHub, Actions, Deploy, Run workflow. It needs a Google service account that GitHub may act
as, and three repository secrets. Run this once (Cloud Shell works too):

```
PROJECT_ID=YOUR_PROJECT_ID   # from step 2
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
REPO=YOUR_GITHUB_USER/chess-explainer
SA=github-deployer@$PROJECT_ID.iam.gserviceaccount.com

gcloud services enable iamcredentials.googleapis.com sts.googleapis.com --project $PROJECT_ID

# The account the deploys run as, with what `gcloud run deploy --source .` needs
gcloud iam service-accounts create github-deployer --project $PROJECT_ID \
  --display-name "GitHub Actions deployer"
sleep 30   # a new service account takes a few seconds before it can be granted roles
for role in roles/run.admin roles/cloudbuild.builds.editor roles/artifactregistry.writer \
            roles/storage.admin roles/iam.serviceAccountUser roles/serviceusage.serviceUsageConsumer \
            roles/logging.viewer; do
  gcloud projects add-iam-policy-binding $PROJECT_ID --member "serviceAccount:$SA" --role $role \
    --condition None --quiet > /dev/null
done

# Let GitHub Actions, for this repository's main branch only, act as that account (no key to leak)
gcloud iam workload-identity-pools create github --project $PROJECT_ID --location global \
  --display-name "GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc chess-explainer --project $PROJECT_ID \
  --location global --workload-identity-pool github --display-name "chess-explainer repo" \
  --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition "assertion.repository == '$REPO' && assertion.ref == 'refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding $SA --project $PROJECT_ID \
  --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO"

# The values for the GitHub secrets
echo "GCP_WORKLOAD_IDENTITY_PROVIDER = projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/chess-explainer"
echo "GCP_SERVICE_ACCOUNT = $SA"
```

Then on GitHub, repository Settings, Secrets and variables, Actions, New repository secret, add:

- `GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_SERVICE_ACCOUNT`: the two values printed above.
- `CHESS_EXPLAINER_PASSWORD`: the site password (letters and digits only, as in step 7). Every deploy sets it, so
  change the password by changing this secret and re-running the Deploy workflow; a password set with
  `gcloud run services update` is overwritten by the next deploy.

(With the GitHub CLI: `gh secret set NAME --repo $REPO`, which asks for the value.)

**Fallback, a service account key.** If your organisation blocks Workload Identity Federation, skip the two
`workload-identity-pools` commands and the `add-iam-policy-binding` after them, create a key instead, and store it
as the secret `GCP_SA_KEY` (leave `GCP_WORKLOAD_IDENTITY_PROVIDER` unset). A key never expires, so delete the file
after adding the secret:

```
gcloud iam service-accounts keys create key.json --iam-account $SA
gh secret set GCP_SA_KEY --repo $REPO < key.json && rm key.json
```

**Require the tests before merging.** GitHub, repository Settings, Rules, Rulesets, New ruleset, New branch
ruleset. Name it `main`, set Enforcement status to Active, under Target branches add "Include default branch",
tick "Require status checks to pass", add the check `All tests`, and create it. (Or Settings, Branches, Add
classic branch protection rule for `main` with "Require status checks to pass before merging" and `All tests`.)
The check appears in the search box once the Tests workflow has run at least once.

## How it protects itself

The server runs with `--public --trust-proxy --no-cache`:

- A shared password (HTTP Basic, any user name) protects the page and the API. Ten wrong passwords from one
  visitor lock that visitor out for ten minutes. `/healthz` is the only open address.
- Games are refused above 120 moves (`--max-plies`), and each visitor gets 15 analyses an hour (`--rate-limit`).
  Visitors are told apart by the address Google's front end adds to `X-Forwarded-For` (`--trust-proxy`; use that flag
  only behind a proxy that sets it).
- Nothing is stored: no analysis cache (`--no-cache`), and the server logs no games. The page says so
  ("Games you analyse are sent to this server and are not stored.").
- The limits are counted per container, so two containers can allow a little more than the numbers above.

## Trying the container on your own computer

If you have Docker (for example Docker Desktop):

```
docker build -t chess-explainer .
docker run --rm -p 8080:8080 -e CHESS_EXPLAINER_PASSWORD=secret -e WORKERS=4 chess-explainer
# open http://localhost:8080 and log in with any user name and "secret"
```

If the container ever stops with "illegal instruction", the machine's CPU lacks AVX2: build with
`--build-arg STOCKFISH_ARCH=x86-64-sse41-popcnt`.
