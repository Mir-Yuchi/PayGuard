# Reset the demo

With the project's dependencies installed and the local demo PostgreSQL
database running, run this from the repo root:

```sh
npm run demo:reset --prefix web
```

Open the printed URL. The launcher starts a separate local API and a Vite
server, starting at port 5174, with a fresh payment queue and normal routing.
It sets `PAYGUARD_DEMO=1` for this API process to enable mock replies and the
simulated outage.
The queue starts with the owner impersonation (RM95,000), two Meranti
invoices to the changed account ending in 7847, and Kinta (RM12,400).
Open Meranti's RM4,800 invoice first and confirm the supplier reply.
Then open the RM3,200 invoice to see it reuse that verification.
The shared workspace and earlier demo runs remain in PostgreSQL.
Press Ctrl+C and rerun the command to start another clean demo.

Reports uses `GET /evaluation/latest`. For a local preview of the report
with labeled sample counts, run `VITE_PAYGUARD_SAMPLE_REPORT=1 npm run demo:reset --prefix web`.

The [browser captures](shots/) show the complete Meranti walkthrough and
the live report at 390px and 1440px.
