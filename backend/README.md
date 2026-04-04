# Aletheia Backend

Flask web service for the Aletheia reading program.

## Files required in this folder

Copy these from the desktop app folder:

| File | Description |
|------|-------------|
| `ephemeris.py` | Ephemeris reader |
| `interpreter.py` | Aletheia interpretation engine |
| `house.py` | Solar house system |
| `aletheia_interpretation.json` | Interpretation text database |
| `EPH.bin` | Planetary position database (binary) |

The files `api.py`, `requirements.txt`, `render.yaml` are already here.

## Local testing

```bash
pip install -r requirements.txt
ANTHROPIC_API_KEY=sk-ant-... SKIP_PAYMENT=1 python api.py
```

Then test:
```bash
curl -X POST http://localhost:5000/reading \
  -H "Content-Type: application/json" \
  -d '{"year":1990,"month":6,"day":15,"hour":14,"minute":0,"lat":-23.5,"lon":150.5}'
```

## Deploying to Render.com

1. Create a GitHub repository
2. Push this entire `backend/` folder as the root of the repo
3. Go to render.com → New → Web Service
4. Connect your GitHub repo
5. Render detects `render.yaml` automatically
6. In the Render dashboard, add these environment variables:
   - `ANTHROPIC_API_KEY` — your Anthropic key
   - `STRIPE_SECRET_KEY` — from stripe.com dashboard
   - `STRIPE_WEBHOOK_SECRET` — from Stripe webhook settings
   - `ALLOWED_ORIGIN` — your website URL

## EPH.bin note

EPH.bin is a large binary file. Git handles binaries poorly for large files.
If it's over 100MB, use [Git LFS](https://git-lfs.github.com/) or
upload it to Render as a [Persistent Disk](https://render.com/docs/disks).

## Stripe setup

1. Create account at stripe.com
2. Go to Products → Create product: "Aletheia Personal Reading", price $20.00 AUD
3. Get your secret key from Developers → API Keys
4. Set up a webhook (Developers → Webhooks) pointing to `https://your-render-url/stripe-webhook`
   for the event `checkout.session.completed`
5. Copy the webhook signing secret
