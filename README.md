# MaskGuard – Real-Time Face Mask Detection System

Django (MVT) implementation of the project *Real-Time Face Mask Detection System Using MobileNet*.
Pipeline from section 3.2: **input → face detection (MTCNN) → preprocessing (224×224) → MobileNetV2 classification → output (green/red box, confidence, alert)**.

## Quick start

```bash
./setup.sh            # Windows: setup.bat   (venv, dependencies, migrations, first admin)
python manage.py runserver
```
Open http://127.0.0.1:8000 and sign in. Camera access needs `localhost` or HTTPS.

For the local CPU model install the ML extras: `pip install -r requirements-ml.txt` (TensorFlow 2.12+, MTCNN).
Without them the app still runs; the external engine (below) can take over.

### Train the local model (document section 3.2.3)
Put images in two folders named `with_mask/` and `without_mask/` (nested `Train/WithMask/...` layouts also work), then:
```bash
python manage.py train_model --dataset ./dataset --epochs 20 --batch-size 32 --learning-rate 0.0001 --activate
```
This splits 65/15/20 (3,833 images → 2,492 / 574 / 767, as in Table 3.1), fine-tunes the last 20 MobileNetV2 layers
with the 512-256-128-64 head, saves `ml_models/mask_classifier.keras`, and records training history, accuracy, precision,
recall, F1, confusion matrix and model size in the database. The dashboard shows them against the 95% / 20 FPS / 40 MB targets.
Augmentation defaults follow the document (rotation ±90°, scale 1–2); if accuracy falls short, tune `--rotation`,
`--zoom-max`, `--learning-rate`, `--epochs`, `--batch-size` (objective 5).

### External API engine (alternative to the CPU model)
**Engine settings** (administrators) lets you switch the active engine, enable automatic fallback, and configure the API:
endpoint URL, auth style, request format, and how the response maps to the contract. Defaults match a Roboflow-style detector
(`predictions[]` with `x,y,width,height,class,confidence`); set the key in the environment (`EXTERNAL_API_KEY`, or the name you choose).
For Roboflow Serverless, set `ROBOFLOW_API_URL=https://serverless.roboflow.com` and
`ROBOFLOW_MODEL_ID=project/version` in `.env`. MaskGuard appends the model ID, sends the image as a base64 request body,
and authenticates with the `EXTERNAL_API_KEY` as a Bearer token (recommended by Roboflow), overriding the corresponding
endpoint and request settings saved in Engine settings.
Use **Test connection** to verify credentials and response mapping. Compare engines on the same held-out images:
```bash
python manage.py evaluate_engine --engine local --dataset ./dataset
python manage.py evaluate_engine --engine external --dataset ./dataset --limit 100
```
Whatever the engine, downstream code receives identical output: faces with box, `with_mask`/`without_mask`, confidence.
The API key is read from the environment and never stored in the database.

## Requirements traceability
| Document requirement | Where |
|---|---|
| Detect faces in frames/images; multiple faces | `engines/face_detectors.py`, `local_engine.py` |
| Classify with/without mask | `engines/classifiers.py`, `modelops/training.py` |
| Real-time live streams | Live monitor (`detection/static/detection/live.js`, `/detection/api/frame/`) |
| Green/red boxes + confidence | `detection/annotate.py`, live canvas |
| Alert when unmasked | event `unmasked_face_detected` → `alerts` (DB alert, sound/banner, optional email) |
| ≥95% accuracy, ≥20 FPS, <40 MB, no GPU | measured and shown on Dashboard and Model performance |
| Accuracy / precision / recall / F1 | `modelops/metrics.py`, `evaluate_engine` |
| SQLite persistence | `docs/DATABASE.md` |
| Login / register | `accounts` |

## Operations
* Retention: `python manage.py purge_records --days 90` (snapshots are privacy-sensitive; schedule it).
* Roles: **Administrator** (engines, users, delete) and **Operator** (detect, handle alerts). Register creates operators; `createsuperuser` creates admins.
* Alert emails go to administrators who enable *notify me* in their profile (console backend by default; set `EMAIL_BACKEND`).
* Frame rate depends on hardware: MTCNN on CPU may fall below 20 FPS on weak machines. Choose the OpenCV detector in Engine settings, lower `FRAME_MAX_WIDTH`, or use the external engine. The measured figure is always shown.
* Production: set `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, serve behind HTTPS. Live counters use Django's cache (per-process); run a single worker process or configure a shared cache.

## Tests
```bash
python -m unittest discover -s tests/unit -t .     # framework-free: adapters, split, augmentation, metrics, architecture rules
python tests/static_check.py                        # compile + template/URL consistency
python manage.py collectstatic --noinput           # required by manifest storage during tests
python manage.py test tests.integration             # Django flows: auth, live frame -> alert, failover, permissions
```
See `docs/ARCHITECTURE.md` for the module rules.

## Railway production deployment

The repository includes a Dockerfile and a GitHub Actions CI workflow. The default local engine requires TensorFlow and a trained model, neither of which is included in the production image. Configure and select the external engine after deployment, or supply a custom image and model for local inference.

1. Push this repository to GitHub. In Railway, create a service from the repository and select `main`. Attach a persistent volume mounted at `/data` before the first production deployment. Set `MASKGUARD_DATA_DIR=/data`; SQLite and uploaded media will live there. Use one replica and one Gunicorn worker, and arrange regular volume backups. Deployments with a volume can have brief downtime. A volume is required: container files are otherwise ephemeral.
2. Set Railway variables: `DJANGO_DEBUG=false`, a long random `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` as a comma-separated list of your Railway and custom hostnames, and `DJANGO_CSRF_TRUSTED_ORIGINS` as their comma-separated HTTPS origins. Set `ALLOW_REGISTRATION=false` if public registration is not intended. Configure `EXTERNAL_API_KEY`, `ROBOFLOW_API_URL`, and `ROBOFLOW_MODEL_ID` if using Roboflow. Create the public Railway domain in Networking and add it to both host/origin variables. Do not commit credentials.
3. Set the service healthcheck path to `/health/` and the timeout to 300 seconds. In the service's GitHub settings, enable **Wait for CI** and verify GitHub permissions. Railway then waits for every GitHub Actions check suite for a push to pass before deploying it. This setting cannot be enabled by the repository files. Confirm CI has passed for the first commit before manually deploying. Subsequent pushes to `main` deploy automatically after CI passes. See [Railway's GitHub autodeploy documentation](https://docs.railway.com/deployments/github-autodeploys).
4. After the first deployment, use the Railway service shell to run `python manage.py createsuperuser`, sign in, and configure and test the external engine in Engine settings. Migrations run at startup; static assets are collected during the image build. The `/health/` endpoint is used by Railway during deployment.

Run the same CI checks locally with:

```sh
pip install -r requirements.txt
python -m unittest discover -s tests/unit -t .
python tests/static_check.py
python manage.py collectstatic --noinput
python manage.py test tests.integration
python manage.py check
python manage.py makemigrations --check --dry-run
```

### Set Railway variables with the CLI

Install the [Railway CLI](https://docs.railway.com/cli), log in with `railway login`, and link the project with `railway link`. Then run:

```sh
python scripts/setup_railway.py --service YOUR_SERVICE --environment production --domain YOUR_APP.up.railway.app
```

The script sets missing production variables, generates a secret key when needed, and preserves existing values. It stages changes without triggering a deployment for each variable. Attach a volume at `/data` separately, enable **Wait for CI**, and apply the staged changes or redeploy. Add custom domains to the host and CSRF origin variables and set external API credentials as needed. The script does not configure the volume or Railway's CI gate.
